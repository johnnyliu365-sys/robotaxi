from __future__ import annotations

from .event_parser import LineEventParser
from .models import GroupRuntimeContext, ParsedLineEvent, RawLineEvent
from .state_machine import OrderStateMachine


class ContextResolver:
    def __init__(
        self,
        parser: LineEventParser | None = None,
        state_machine: OrderStateMachine | None = None,
    ) -> None:
        self.parser = parser or LineEventParser()
        self.state_machine = state_machine or OrderStateMachine()

    def apply(self, ctx: GroupRuntimeContext, event: ParsedLineEvent) -> GroupRuntimeContext:
        return self.state_machine.transition(ctx, event).context

    def replay(
        self,
        group_id: str,
        events: list[RawLineEvent],
        initial_ctx: GroupRuntimeContext | None = None,
    ) -> GroupRuntimeContext:
        current = initial_ctx or GroupRuntimeContext(
            tenant_id="system",
            board_id="system",
            group_id=group_id,
            group_role="resolver",
            rule_profile_id="default",
        )
        for raw in sorted(events, key=lambda item: (item.received_at_ms, item.ingest_sequence or 0, item.event_id)):
            current = self.apply(current, self.parser.parse(raw))
        return current
