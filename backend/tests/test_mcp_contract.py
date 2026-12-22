"""Wire contract tests for the MCP server: the eight names, their schemas, their text.

Why over the protocol: an external assistant only ever sees tools/list, so the test
reads exactly that instead of inspecting the Python registry, and a renamed tool or
a dropped schema fails here first.
"""

from __future__ import annotations

from typing import Any

FROZEN_TOOL_NAMES = [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
]


async def list_tools(mcp_connect: Any, headers: dict[str, str]) -> dict[str, Any]:
    """Read tools/list once and key the tools by their wire name."""
    async with mcp_connect(headers=headers) as session:
        listed = await session.list_tools()
    return {tool.name: tool for tool in listed.tools}


async def test_tools_list_is_exactly_the_eight_frozen_names(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    tools = await list_tools(mcp_connect, user["headers"])
    assert sorted(tools) == sorted(FROZEN_TOOL_NAMES)


async def test_every_tool_publishes_input_and_output_schemas(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    tools = await list_tools(mcp_connect, user["headers"])
    for name, tool in tools.items():
        assert tool.inputSchema["type"] == "object", name
        assert tool.inputSchema["properties"] is not None, name
        assert tool.outputSchema is not None, name
        assert tool.outputSchema["type"] == "object", name
        assert tool.inputSchema["additionalProperties"] is False, name


async def test_place_order_declares_the_confirmation_id_requirement(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    tools = await list_tools(mcp_connect, user["headers"])
    schema = tools["place_order"].inputSchema
    assert "confirmation_id" in schema["properties"]
    # The field is optional on the wire on purpose: a missing id must answer with the
    # typed confirmation_required refusal, not a protocol level schema error.
    assert schema.get("required", []) == []


async def test_no_tool_accepts_identity_arguments(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    tools = await list_tools(mcp_connect, user["headers"])
    forbidden = {"user_id", "address", "address_line", "allergens", "email", "lat", "lng"}
    for name, tool in tools.items():
        assert not forbidden & set(tool.inputSchema["properties"]), name


async def test_a_malformed_dish_id_is_rejected_by_the_schema(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    async with mcp_connect(headers=user["headers"]) as session:
        result = await session.call_tool("add_to_cart", {"dish_id": "not-a-dish"})
    assert result.isError is True
    assert "dish_id" in result.content[0].text


async def test_every_tool_description_states_its_preconditions(
    seeded_db: None, eval_user: Any, mcp_connect: Any
) -> None:
    user = await eval_user(diet="veg")
    tools = await list_tools(mcp_connect, user["headers"])
    for name, tool in tools.items():
        assert tool.description, name
        assert len(tool.description) > 40, name
    place = tools["place_order"].description.lower()
    assert "confirmation_id" in place
    assert "preview_order" in place
    assert "confirmation" in place
