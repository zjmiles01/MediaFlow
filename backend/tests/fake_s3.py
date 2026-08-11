import io
from typing import Any
from urllib.parse import quote


class ClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class TrackingBody(io.BytesIO):
    def __init__(self, payload: bytes, reads: list[int]) -> None:
        super().__init__(payload)
        self._reads = reads

    def read(self, size: int = -1) -> bytes:
        chunk = super().read(size)
        self._reads.append(len(chunk))
        return chunk


class FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.buckets: set[str] = set()
        self.reads: list[int] = []
        self.signed: list[tuple[str, dict[str, Any], int]] = []

    def head_bucket(self, Bucket: str) -> dict[str, Any]:
        if Bucket not in self.buckets:
            raise ClientError("404")
        return {}

    def create_bucket(self, Bucket: str) -> dict[str, Any]:
        self.buckets.add(Bucket)
        return {}

    def put_object(self, Bucket: str, Key: str, Body: bytes) -> dict[str, Any]:
        self.objects[Key] = bytes(Body)
        return {}

    def upload_file(self, Filename: str, Bucket: str, Key: str) -> None:
        with open(Filename, "rb") as handle:
            self.objects[Key] = handle.read()

    def download_file(self, Bucket: str, Key: str, Filename: str) -> None:
        payload = self._require(Key)
        with open(Filename, "wb") as handle:
            handle.write(payload)

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        return {"Body": TrackingBody(self._require(Key), self.reads)}

    def head_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        return {"ContentLength": len(self._require(Key))}

    def delete_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        self.objects.pop(Key, None)
        return {}

    def generate_presigned_url(self, operation: str, Params: dict[str, Any], ExpiresIn: int) -> str:
        self.signed.append((operation, Params, ExpiresIn))
        return f"https://s3.test/{Params['Bucket']}/{quote(Params['Key'])}?expires={ExpiresIn}"

    def _require(self, key: str) -> bytes:
        if key not in self.objects:
            raise ClientError("NoSuchKey")
        return self.objects[key]
