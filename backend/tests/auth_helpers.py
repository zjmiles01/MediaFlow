from httpx import AsyncClient

ORIGIN = "http://localhost:5173"


def csrf_headers(client: AsyncClient) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": client.cookies["mediaflow_csrf"]}


async def sign_up(
    client: AsyncClient, email: str = "person@example.com", password: str = "correct horse"
) -> dict:
    response = await client.post(
        "/api/v1/auth/sign-up",
        json={"email": email, "password": password},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()
