from io import BytesIO
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from PIL import Image, ImageChops, ImageFilter, UnidentifiedImageError
from rembg import new_session, remove


app = FastAPI(title="ID Photo Composer")


SIZE_MAP = {
    "1inch": (295, 413),
    "2inch": (413, 626),
}

COLOR_MAP = {
    "blue": (22, 119, 255),
    "white": (255, 255, 255),
    "red": (255, 77, 79),
}

REMBG_SESSION = None


def _trim_transparent_edges(image: Image.Image) -> Image.Image:
    alpha = image.getchannel("A")
    bbox = alpha.getbbox()
    if not bbox:
        raise HTTPException(status_code=400, detail="Uploaded image is fully transparent")
    return image.crop(bbox)


def _has_transparent_area(image: Image.Image) -> bool:
    alpha = image.getchannel("A")
    return alpha.getextrema()[0] < 255


def _ensure_transparent_person(image: Image.Image, message: str) -> None:
    if not _has_transparent_area(image):
        raise HTTPException(status_code=400, detail=message)


def _get_rembg_session():
    global REMBG_SESSION
    if REMBG_SESSION is None:
        REMBG_SESSION = new_session("u2net_human_seg")
    return REMBG_SESSION


def _get_output_size(size_type: str, width: int, height: int) -> tuple[int, int]:
    if size_type in SIZE_MAP:
        return SIZE_MAP[size_type]

    if size_type != "custom":
        raise HTTPException(
            status_code=400,
            detail="size_type must be one of: 1inch, 2inch, custom",
        )

    if width <= 0 or height <= 0:
        raise HTTPException(status_code=400, detail="width and height must be positive")

    if width > 4000 or height > 4000:
        raise HTTPException(status_code=400, detail="width and height must be <= 4000")

    return width, height


async def _read_uploaded_image(image: UploadFile) -> Image.Image:
    try:
        image_bytes = await image.read()
        return Image.open(BytesIO(image_bytes)).convert("RGBA")
    except UnidentifiedImageError as exc:
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid image") from exc


def _remove_background(image: Image.Image) -> Image.Image:
    try:
        output = remove(
            image,
            session=_get_rembg_session(),
            post_process_mask=True,
            alpha_matting=True,
            alpha_matting_foreground_threshold=240,
            alpha_matting_background_threshold=10,
            alpha_matting_erode_size=10,
        )
        person = output.convert("RGBA")
        _ensure_transparent_person(
            person,
            "Background removal did not produce a transparent image. Try a clearer portrait photo.",
        )
        return person
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Background removal failed. Check rembg model download and server dependencies.",
        ) from exc


def _remove_light_edge_artifacts(person: Image.Image) -> Image.Image:
    alpha = person.getchannel("A")
    foreground = alpha.point(lambda p: 255 if p > 12 else 0)
    inner_edge = ImageChops.subtract(foreground, foreground.filter(ImageFilter.MinFilter(9)))

    red, green, blue = person.convert("RGB").split()
    light_red = red.point(lambda p: 255 if p > 175 else 0)
    light_green = green.point(lambda p: 255 if p > 175 else 0)
    light_blue = blue.point(lambda p: 255 if p > 165 else 0)
    light_pixels = ImageChops.darker(ImageChops.darker(light_red, light_green), light_blue)

    artifact_mask = ImageChops.multiply(inner_edge, light_pixels)
    artifact_mask = artifact_mask.filter(ImageFilter.GaussianBlur(0.7))

    cleaned = person.copy()
    cleaned.putalpha(ImageChops.subtract(alpha, artifact_mask))
    return cleaned


def _compose_photo(
    person: Image.Image,
    background: Literal["blue", "white", "red"],
    output_size: tuple[int, int],
    flatten_edges: bool = False,
) -> Image.Image:
    out_w, out_h = output_size
    bg_color = COLOR_MAP[background]

    if flatten_edges:
        person = _remove_light_edge_artifacts(person)

    person = _trim_transparent_edges(person)
    canvas = Image.new("RGB", output_size, bg_color)

    max_person_w = int(out_w * 0.92)
    max_person_h = int(out_h * 0.88)
    scale = min(max_person_w / person.width, max_person_h / person.height)

    new_w = max(1, int(person.width * scale))
    new_h = max(1, int(person.height * scale))

    if flatten_edges:
        # For locally removed backgrounds, blend translucent edge pixels into the
        # target background color so source-background fringes are less visible.
        person_on_bg = Image.new("RGB", person.size, bg_color)
        person_on_bg.paste(person, (0, 0), person)
        resized_person = person_on_bg.resize((new_w, new_h), Image.Resampling.LANCZOS)
    else:
        resized_person = person.resize((new_w, new_h), Image.Resampling.LANCZOS)

    x = (out_w - new_w) // 2
    y = out_h - new_h
    if flatten_edges:
        canvas.paste(resized_person, (x, y))
    else:
        canvas.paste(resized_person, (x, y), resized_person)
    return canvas


def _jpeg_response(image: Image.Image, filename: str) -> StreamingResponse:
    output = BytesIO()
    image.save(output, format="JPEG", quality=95)
    output.seek(0)

    return StreamingResponse(
        output,
        media_type="image/jpeg",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/compose-id-photo")
async def compose_id_photo(
    image: UploadFile = File(...),
    background: str = Form("blue"),
    size_type: str = Form("1inch"),
    width: int = Form(295),
    height: int = Form(413),
):
    if background not in COLOR_MAP:
        raise HTTPException(
            status_code=400,
            detail="background must be one of: blue, white, red",
        )

    output_size = _get_output_size(size_type, width, height)
    person = await _read_uploaded_image(image)
    result = _compose_photo(person, background, output_size)

    return _jpeg_response(result, "id_photo.jpg")


@app.post("/generate-id-photo")
async def generate_id_photo(
    image: UploadFile = File(...),
    background: str = Form("blue"),
    size_type: str = Form("1inch"),
    width: int = Form(295),
    height: int = Form(413),
):
    if background not in COLOR_MAP:
        raise HTTPException(
            status_code=400,
            detail="background must be one of: blue, white, red",
        )

    output_size = _get_output_size(size_type, width, height)
    original = await _read_uploaded_image(image)
    person = _remove_background(original)

    result = _compose_photo(person, background, output_size, flatten_edges=True)
    return _jpeg_response(result, "generated_id_photo.jpg")
