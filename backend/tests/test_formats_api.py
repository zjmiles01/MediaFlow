from httpx import AsyncClient

from app.media.registry import INPUT_FORMATS, OUTPUT_FORMATS


async def test_formats_lists_the_registry(client: AsyncClient) -> None:
    response = await client.get("/api/v1/formats")
    body = response.json()

    assert response.status_code == 200
    assert {fmt["name"] for fmt in body["inputs"]} == set(INPUT_FORMATS)
    assert {fmt["name"] for fmt in body["outputs"]} == set(OUTPUT_FORMATS)


async def test_formats_never_offer_a_no_op_conversion(client: AsyncClient) -> None:
    body = (await client.get("/api/v1/formats")).json()

    for fmt in body["inputs"]:
        assert fmt["name"] not in fmt["targets"]
        assert fmt["targets"]


async def test_formats_expose_the_upload_limits(client: AsyncClient) -> None:
    limits = (await client.get("/api/v1/formats")).json()["limits"]

    assert limits["max_upload_bytes"] > 0
    assert limits["conversion_timeout_seconds"] > 0
    assert limits["quick_workspace_ttl_minutes"] > 0


async def test_audio_inputs_do_not_offer_video_targets(client: AsyncClient) -> None:
    body = (await client.get("/api/v1/formats")).json()
    video_outputs = {fmt["name"] for fmt in body["outputs"] if fmt["media_type"] == "video"}

    for fmt in body["inputs"]:
        if fmt["media_type"] == "audio":
            assert not video_outputs.intersection(fmt["targets"])
