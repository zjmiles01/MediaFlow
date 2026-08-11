import uuid

from httpx import AsyncClient

BASE = "/api/v1/workspaces/temporary"
SESSIONS = "/api/v1/sessions/anonymous"


async def workspace_id(client: AsyncClient) -> str:
    await client.post(SESSIONS)
    return (await client.post(BASE, json={"name": "Clips"})).json()["id"]


async def make_folder(client: AsyncClient, ws: str, name: str, parent: str | None = None) -> dict:
    response = await client.post(f"{BASE}/{ws}/folders", json={"name": name, "parent_id": parent})
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_folder(client: AsyncClient) -> None:
    ws = await workspace_id(client)

    folder = await make_folder(client, ws, "Raw footage")

    assert folder["name"] == "Raw footage"
    assert folder["parent_id"] is None


async def test_create_nested_folders(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    parent = await make_folder(client, ws, "Raw")

    child = await make_folder(client, ws, "2026", parent["id"])
    grandchild = await make_folder(client, ws, "August", child["id"])

    detail = (await client.get(f"{BASE}/{ws}")).json()
    assert {item["name"] for item in detail["folders"]} == {"Raw", "2026", "August"}
    assert grandchild["parent_id"] == child["id"]


async def test_duplicate_sibling_names_are_rejected(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    await make_folder(client, ws, "Raw")

    response = await client.post(f"{BASE}/{ws}/folders", json={"name": "Raw"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_folder_name"


async def test_same_name_is_allowed_under_different_parents(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    first = await make_folder(client, ws, "A")
    second = await make_folder(client, ws, "B")

    await make_folder(client, ws, "Raw", first["id"])
    response = await client.post(
        f"{BASE}/{ws}/folders", json={"name": "Raw", "parent_id": second["id"]}
    )

    assert response.status_code == 201


async def test_rename_folder(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    folder = await make_folder(client, ws, "Raw")

    response = await client.patch(f"{BASE}/{ws}/folders/{folder['id']}", json={"name": "Footage"})

    assert response.status_code == 200
    assert response.json()["name"] == "Footage"


async def test_rename_onto_an_existing_sibling_is_rejected(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    await make_folder(client, ws, "Raw")
    other = await make_folder(client, ws, "Edited")

    response = await client.patch(f"{BASE}/{ws}/folders/{other['id']}", json={"name": "Raw"})

    assert response.status_code == 409


async def test_move_folder_into_another(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    parent = await make_folder(client, ws, "Raw")
    child = await make_folder(client, ws, "August")

    response = await client.patch(
        f"{BASE}/{ws}/folders/{child['id']}", json={"parent_id": parent["id"], "move": True}
    )

    assert response.status_code == 200
    assert response.json()["parent_id"] == parent["id"]


async def test_move_folder_back_to_the_root(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    parent = await make_folder(client, ws, "Raw")
    child = await make_folder(client, ws, "August", parent["id"])

    response = await client.patch(
        f"{BASE}/{ws}/folders/{child['id']}", json={"parent_id": None, "move": True}
    )

    assert response.status_code == 200
    assert response.json()["parent_id"] is None


async def test_folder_cannot_be_moved_into_itself(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    folder = await make_folder(client, ws, "Raw")

    response = await client.patch(
        f"{BASE}/{ws}/folders/{folder['id']}", json={"parent_id": folder["id"], "move": True}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_folder_move"


async def test_folder_cannot_be_moved_into_its_own_descendant(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    root = await make_folder(client, ws, "Raw")
    child = await make_folder(client, ws, "2026", root["id"])
    grandchild = await make_folder(client, ws, "August", child["id"])

    response = await client.patch(
        f"{BASE}/{ws}/folders/{root['id']}", json={"parent_id": grandchild["id"], "move": True}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_folder_move"


async def test_folder_from_another_workspace_cannot_be_used_as_a_parent(
    client: AsyncClient,
) -> None:
    first = await workspace_id(client)
    second = (await client.post(BASE, json={"name": "Other"})).json()["id"]
    foreign = await make_folder(client, second, "Foreign")

    response = await client.post(
        f"{BASE}/{first}/folders", json={"name": "Child", "parent_id": foreign["id"]}
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "folder_not_found"


async def test_unknown_folder_returns_404(client: AsyncClient) -> None:
    ws = await workspace_id(client)

    response = await client.patch(f"{BASE}/{ws}/folders/{uuid.uuid4()}", json={"name": "x"})

    assert response.status_code == 404


async def test_delete_empty_folder(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    folder = await make_folder(client, ws, "Raw")

    response = await client.delete(f"{BASE}/{ws}/folders/{folder['id']}")

    assert response.status_code == 204
    assert (await client.get(f"{BASE}/{ws}")).json()["folders"] == []


async def test_deleting_a_folder_with_children_needs_recursive(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    parent = await make_folder(client, ws, "Raw")
    await make_folder(client, ws, "2026", parent["id"])

    blocked = await client.delete(f"{BASE}/{ws}/folders/{parent['id']}")

    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "folder_not_empty"


async def test_recursive_delete_removes_the_subtree(client: AsyncClient) -> None:
    ws = await workspace_id(client)
    parent = await make_folder(client, ws, "Raw")
    child = await make_folder(client, ws, "2026", parent["id"])
    await make_folder(client, ws, "August", child["id"])

    response = await client.delete(f"{BASE}/{ws}/folders/{parent['id']}?recursive=true")

    assert response.status_code == 204
    assert (await client.get(f"{BASE}/{ws}")).json()["folders"] == []
