import pytest

from app.config import get_settings
from app.storage import get_storage

# Smallest valid-looking headers for each format; the API sniffs magic bytes
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64


def _key_from_url(url: str) -> str:
    return url.split(f"/{get_settings().s3_bucket}/", 1)[1]


async def upload(client, product_id, headers, data=PNG, filename="photo.png", ctype="image/png"):
    return await client.post(
        f"/products/{product_id}/images",
        files={"file": (filename, data, ctype)},
        headers=headers,
    )


@pytest.mark.parametrize(
    ("data", "ext"), [(PNG, ".png"), (JPEG, ".jpg"), (WEBP, ".webp")], ids=["png", "jpeg", "webp"]
)
async def test_upload_image_stores_object(client, admin_headers, make_product, data, ext):
    product = await make_product()
    resp = await upload(client, product["id"], admin_headers, data=data)
    assert resp.status_code == 201, resp.text
    image = resp.json()
    assert image["url"].endswith(ext)
    assert image["position"] == 0

    stored = await get_storage().get(_key_from_url(image["url"]))
    assert stored == data

    listed = (await client.get("/products/thinkpad-x1")).json()
    assert [i["id"] for i in listed["images"]] == [image["id"]]


async def test_images_get_increasing_positions(client, admin_headers, make_product):
    product = await make_product()
    positions = [
        (await upload(client, product["id"], admin_headers)).json()["position"] for _ in range(3)
    ]
    assert positions == [0, 1, 2]


async def test_content_is_sniffed_not_trusted(client, admin_headers, make_product):
    product = await make_product()
    # Claims to be a PNG but is actually a script
    resp = await upload(client, product["id"], admin_headers, data=b"#!/bin/sh\nrm -rf /")
    assert resp.status_code == 415


async def test_too_large_image_rejected(client, admin_headers, make_product, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_image_size_mb", 1)
    product = await make_product()
    big = PNG + b"\x00" * (1024 * 1024)
    resp = await upload(client, product["id"], admin_headers, data=big)
    assert resp.status_code == 413


async def test_upload_requires_admin(client, customer_headers, make_product):
    product = await make_product()
    assert (await upload(client, product["id"], {})).status_code == 401
    assert (await upload(client, product["id"], customer_headers)).status_code == 403


async def test_upload_to_unknown_product_is_404(client, admin_headers):
    assert (await upload(client, 999, admin_headers)).status_code == 404


async def test_image_limit(client, admin_headers, make_product, monkeypatch):
    monkeypatch.setattr("app.api.products.MAX_IMAGES_PER_PRODUCT", 2)
    product = await make_product()
    for _ in range(2):
        assert (await upload(client, product["id"], admin_headers)).status_code == 201
    assert (await upload(client, product["id"], admin_headers)).status_code == 409


async def test_delete_image_removes_object(client, admin_headers, make_product):
    product = await make_product()
    image = (await upload(client, product["id"], admin_headers)).json()
    key = _key_from_url(image["url"])

    resp = await client.delete(
        f"/products/{product['id']}/images/{image['id']}", headers=admin_headers
    )
    assert resp.status_code == 204
    assert not await get_storage().exists(key)
    assert (await client.get("/products/thinkpad-x1")).json()["images"] == []


async def test_delete_image_of_other_product_is_404(client, admin_headers, make_product):
    first = await make_product()
    second = await make_product(slug="other")
    image = (await upload(client, first["id"], admin_headers)).json()
    resp = await client.delete(
        f"/products/{second['id']}/images/{image['id']}", headers=admin_headers
    )
    assert resp.status_code == 404


async def test_deleting_product_removes_its_objects(client, admin_headers, make_product):
    product = await make_product()
    keys = [
        _key_from_url((await upload(client, product["id"], admin_headers)).json()["url"])
        for _ in range(2)
    ]
    assert (
        await client.delete(f"/products/{product['id']}", headers=admin_headers)
    ).status_code == 204
    for key in keys:
        assert not await get_storage().exists(key)


def _anonymous_s3():
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config

    s = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=s.s3_endpoint_url,
        region_name=s.s3_region,
        config=Config(signature_version=UNSIGNED, s3={"addressing_style": "path"}),
    )


async def test_images_are_public_but_bucket_is_read_only(client, admin_headers, make_product):
    from botocore.exceptions import ClientError

    product = await make_product()
    key = _key_from_url((await upload(client, product["id"], admin_headers)).json()["url"])
    bucket = get_settings().s3_bucket
    anon = _anonymous_s3()

    # Anyone can fetch an image...
    assert anon.get_object(Bucket=bucket, Key=key)["Body"].read() == PNG
    # ...but nobody without credentials can upload
    with pytest.raises(ClientError):
        anon.put_object(Bucket=bucket, Key="products/evil.png", Body=b"x")
