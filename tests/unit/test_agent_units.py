import asyncio
from types import SimpleNamespace as NS

import pytest

from app.agent.confirmation import is_affirmative
from app.agent.llm_provider import OpenAICompatibleProvider, TextDelta, ToolCall, Usage
from app.agent.tools import tool_schemas


@pytest.mark.parametrize("text,expected", [
    ("Yes, confirm.", True), ("yes", True), ("Confirm", True), ("ok go ahead", True), ("Yes please place the order", True),
    ("sure, place it", True), ("haan kar do", True), ("I would like to place the order", True),
    ("ok show me cheaper options", False), ("yes but make it two", False), ("no", False),
    ("don't place it", False), ("yes, and add a cold coffee", False), ("what's my total?", False),
    ("", False), ("   ", False), ("cancel", False),
    ("yes " * 11, False),
])
def test_is_affirmative(text, expected):
    assert is_affirmative(text) is expected


def test_tool_schemas_never_expose_identity_or_confirmation_fields():
    schemas = tool_schemas()
    names = {s["function"]["name"] for s in schemas}
    assert names == {"search_restaurants", "get_menu", "add_to_cart", "update_cart_item", "remove_from_cart",
                     "clear_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
    for s in schemas:
        props = set(s["function"]["parameters"].get("properties", {}))
        assert not props & {"user_id", "confirmation_id", "confirm_high_value"}, s["function"]["name"]
        assert s["function"]["parameters"]["type"] == "object"


def _chunk(content=None, tool_calls=None, usage=None, choices=True):
    return NS(choices=[NS(delta=NS(content=content, tool_calls=tool_calls))] if choices else [], usage=usage)


def _tc(index, id=None, name=None, args=None):
    return NS(index=index, id=id, function=NS(name=name, arguments=args))


def test_provider_assembles_streamed_tool_calls_and_usage():
    chunks = [
        _chunk(content="Let me "), _chunk(content="check."),
        _chunk(tool_calls=[_tc(0, "call_1", "add_to_cart", '{"dish_id"')]),
        _chunk(tool_calls=[_tc(0, None, None, ': "D0001", "quantity": 2}')]),
        _chunk(tool_calls=[_tc(1, "call_2", "view_cart", "{}")]),
        _chunk(choices=False, usage=NS(prompt_tokens=11, completion_tokens=7)),
    ]

    class Completions:
        async def create(self, **kwargs):
            self.kwargs = kwargs
            async def gen():
                for c in chunks:
                    yield c
            return gen()

    comp = Completions()
    p = OpenAICompatibleProvider(name="x", base_url="http://x", api_key="k", model="m", temperature=0,
                                 max_tokens=10, timeout=5, extra_body={"a": 1})
    p.client = NS(chat=NS(completions=comp))

    async def collect():
        return [e async for e in p.stream([{"role": "user", "content": "hi"}], tool_schemas())]

    events = asyncio.run(collect())
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Let me ", "check."]
    calls = [e for e in events if isinstance(e, ToolCall)]
    assert [(c.id, c.name, c.arguments) for c in calls] == [
        ("call_1", "add_to_cart", '{"dish_id": "D0001", "quantity": 2}'), ("call_2", "view_cart", "{}")]
    assert events[-1] == Usage(11, 7)
    assert comp.kwargs["extra_body"] == {"a": 1} and comp.kwargs["stream"] is True