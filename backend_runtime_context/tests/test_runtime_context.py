import os
import tempfile
import unittest

from backend_runtime_context.event_parser import LineEventParser
from backend_runtime_context.event_store import (
    claim_keyword_from_reply_text,
    claim_keyword_tokens,
    normalize_loose_order_match_text,
)
from backend_runtime_context.models import GroupRuntimeContext, LineEventType, RawLineEvent
from backend_runtime_context.runtime_service import RuntimeContextService
from backend_runtime_context.state_machine import OrderStateMachine


def raw_event(
    event_id,
    raw_text,
    received_at_ms,
    pickup="",
    dropoff="",
    tag="SHADOW_EVIDENCE",
    group_name="MW主群",
    ingest_sequence=None,
):
    payload = {
        "pickup": pickup,
        "dropoff": dropoff,
        "group": group_name,
        "dispatcher": "派單",
        "source_quality": "SOURCE_COMPLETE",
    }
    return RawLineEvent(
        event_id=event_id,
        tenant_id="TEST999",
        board_id="TEST999",
        group_id="mw主群",
        group_name=group_name,
        sender_display_name="派單",
        raw_text=raw_text,
        received_at_ms=received_at_ms,
        ingest_sequence=ingest_sequence,
        source_quality="SOURCE_COMPLETE",
        tag=tag,
        payload=payload,
    )


def shadow_message(
    received_at,
    notification_key,
    pickup,
    dropoff,
    seq,
    selected_raw,
    group="MW主群",
    dispatcher="派單",
    source_quality="SOURCE_COMPLETE",
):
    return "\n".join(
        [
            "ShadowEvidence",
            f"ingest_sequence={seq}",
            f"order_id={notification_key}-{seq}",
            f"received_at={received_at}",
            f"group={group}",
            f"dispatcher={dispatcher}",
            f"notification_key={notification_key}",
            f"source_quality={source_quality}",
            f"selected_raw={selected_raw}",
            f"pickup={pickup}",
            f"dropoff={dropoff}",
            "final_decision=AUTO_CANDIDATE",
        ]
    )


def claim_reply_message(
    received_at,
    group,
    reply_sender,
    reply_text,
    matched_order_id,
    matched_pickup,
    matched_dropoff,
    match_status="UNIQUE_RECENT_ORDER",
):
    return "; ".join(
        [
            "classification=SUSPECTED_DRIVER_CLAIM",
            f"match_status={match_status}",
            f"group={group}",
            f"reply_sender={reply_sender}",
            f"reply_text={reply_text}",
            f"reply_received_at_ms={received_at}",
            f"matched_order_id={matched_order_id}",
            f"matched_order_received_at_ms=1000",
            f"matched_pickup={matched_pickup}",
            f"matched_dropoff={matched_dropoff}",
        ]
    )


def dispatch_mention_message(
    received_at,
    group,
    dispatcher,
    notice_text,
    user_tag="",
    mentions_user_tag=False,
):
    return "; ".join(
        [
            "classification=DISPATCHER_AT_TEXT",
            f"group={group}",
            f"dispatcher={dispatcher}",
            f"notice_received_at_ms={received_at}",
            "notice_ingest_sequence=99",
            f"user_tag={user_tag}",
            f"mentions_user_tag={str(mentions_user_tag).lower()}",
            f"notice_text={notice_text}",
        ]
    )


def foreground_order_message(received_at, group, dispatcher, pickup, dropoff, selected_raw, order_id=""):
    return "; ".join(
        [
            "classification=FOREGROUND_ORDER",
            f"order_id={order_id}",
            f"group={group}",
            f"dispatcher={dispatcher}",
            f"received_at={received_at}",
            "source_quality=SOURCE_FOREGROUND_VISIBLE",
            f"selected_raw={selected_raw}",
            f"pickup={pickup}",
            f"dropoff={dropoff}",
        ]
    )


def foreground_claim_message(
    received_at,
    group,
    reply_sender,
    reply_text,
    matched_order_id,
    matched_pickup,
    matched_dropoff,
):
    return "; ".join(
        [
            "classification=FOREGROUND_CLAIM_REPLY",
            "match_status=UNIQUE_KEYWORD_ORDER",
            f"group={group}",
            f"dispatcher={reply_sender}",
            f"reply_sender={reply_sender}",
            f"reply_text={reply_text}",
            f"reply_received_at_ms={received_at}",
            f"matched_order_id={matched_order_id}",
            f"matched_pickup={matched_pickup}",
            f"matched_dropoff={matched_dropoff}",
            f"matched_order_received_at_ms=1000",
        ]
    )


def foreground_dispatch_message(received_at, group, dispatcher, notice_text):
    return "; ".join(
        [
            "classification=FOREGROUND_DISPATCH_MENTION",
            f"group={group}",
            f"dispatcher={dispatcher}",
            f"notice_received_at_ms={received_at}",
            f"notice_text={notice_text}",
            "mentions_user_tag=false",
        ]
    )


class RuntimeContextTest(unittest.TestCase):
    def setUp(self):
        self.parser = LineEventParser()
        self.machine = OrderStateMachine()

    def test_claim_keyword_normalization_for_eta_question_and_admin_separator(self):
        self.assertEqual(
            claim_keyword_from_reply_text("@皓皓 中山晚15等嗎", "皓皓"),
            "中山",
        )
        self.assertIn("中正路", claim_keyword_tokens("中和中正路"))
        self.assertIn(
            "中和中正路",
            normalize_loose_order_match_text("新北中和區中正路167巷17號"),
        )

    def test_refresh_preserves_active_orders(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mw主群", "runtime", "default")
        first = self.parser.parse(raw_event("e1", "上車：A\n目地：B", 1000, "A", "B"))
        ctx = self.machine.transition(ctx, first).context
        self.assertEqual(len(ctx.active_orders), 1)

        refresh = RawLineEvent(
            event_id="refresh1",
            tenant_id="TEST999",
            board_id="TEST999",
            group_id="mw主群",
            group_name="MW主群",
            sender_display_name="派單",
            raw_text="以上派出 以下重整",
            received_at_ms=2000,
            tag="TEXT",
        )
        result = self.machine.transition(ctx, self.parser.parse(refresh))

        self.assertEqual(len(result.context.active_orders), 1)
        self.assertEqual(result.context.last_refresh_at_ms, 2000)
        self.assertIn("preserved 1 active orders", result.audit_entries[0].reason)

    def test_dispatch_notice_does_not_remove_order(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mw主群", "runtime", "default")
        first = self.parser.parse(raw_event("e1", "上車：A\n目地：B", 1000, "A", "B"))
        ctx = self.machine.transition(ctx, first).context

        dispatch = RawLineEvent(
            event_id="dispatch1",
            tenant_id="TEST999",
            board_id="TEST999",
            group_id="mw主群",
            group_name="MW主群",
            sender_display_name="派單",
            raw_text="A 已派出",
            received_at_ms=2000,
            tag="TEXT",
        )
        result = self.machine.transition(ctx, self.parser.parse(dispatch))

        self.assertEqual(len(result.context.active_orders), 1)
        self.assertEqual(result.actions[0].action_type, "NEEDS_REVIEW")
        self.assertEqual(result.audit_entries[0].reason, "dispatch_notice_observed_without_rule_profile_removal")

    def test_complete_order_absorbs_recent_pickup_only_duplicate(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mw主群", "runtime", "default")
        complete = self.parser.parse(raw_event("complete", "A\nB", 1000, "板橋文化路63號", "台北"))
        ctx = self.machine.transition(ctx, complete).context

        pickup_only = self.parser.parse(raw_event("pickup_only", "板橋文化路63號", 30_000, "板橋文化路63號", ""))
        result = self.machine.transition(ctx, pickup_only)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.dropoff_text, "台北")
        self.assertEqual(order.state.value, "ACTIVE")
        self.assertIn("complete", order.source_event_ids)
        self.assertIn("pickup_only", order.source_event_ids)

    def test_later_complete_order_absorbs_existing_pickup_only(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mw主群", "runtime", "default")
        pickup_only = self.parser.parse(raw_event("pickup_only", "板橋文化路63號", 1000, "板橋文化路63號", ""))
        ctx = self.machine.transition(ctx, pickup_only).context

        complete = self.parser.parse(raw_event("complete", "板橋文化路63號\n下車：台北", 30_000, "板橋文化路63號", "台北"))
        result = self.machine.transition(ctx, complete)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.pickup_text, "板橋文化路63號")
        self.assertEqual(order.dropoff_text, "台北")
        self.assertIn("pickup_only", order.source_event_ids)
        self.assertIn("complete", order.source_event_ids)
        self.assertEqual(result.audit_entries[0].reason, "complete_order_absorbs_existing_pickup_only")

    def test_decorated_pickup_only_matches_complete_order(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mgmd", "runtime", "default")
        complete = self.parser.parse(raw_event(
            "complete",
            "新北市三重區仁愛街125巷21號\n下車：台北市信義區松廉路3號",
            1_000,
            "新北市三重區仁愛街125巷21號",
            "台北市信義區松廉路3號",
            group_name="MG&MD",
        ))
        ctx = self.machine.transition(ctx, complete).context

        decorated = self.parser.parse(raw_event(
            "decorated",
            "⭐三重區仁愛街125巷21號🔴信義",
            20_000,
            "⭐三重區仁愛街125巷21號🔴信義",
            "",
            group_name="MG&MD",
        ))
        result = self.machine.transition(ctx, decorated)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.dropoff_text, "台北市信義區松廉路3號")
        self.assertEqual(result.audit_entries[0].reason, "pickup_only_matches_complete_order")

    def test_delayed_decorated_pickup_only_matches_complete_order_inside_active_ttl(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mgmd", "runtime", "default")
        complete = self.parser.parse(raw_event(
            "complete",
            "中山北路一段58號\n下車：泰山明志路一段55號",
            1_000,
            "中山北路一段58號",
            "泰山明志路一段55號",
            group_name="MG&MD",
        ))
        ctx = self.machine.transition(ctx, complete).context

        decorated = self.parser.parse(raw_event(
            "decorated",
            "⭐中山北路一段58號🔴泰山🟣電子菸",
            1_000 + (8 * 60_000),
            "⭐中山北路一段58號🔴泰山🟣電子菸",
            "",
            group_name="MG&MD",
        ))
        result = self.machine.transition(ctx, decorated)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.pickup_text, "中山北路一段58號")
        self.assertEqual(order.dropoff_text, "泰山明志路一段55號")
        self.assertEqual(result.audit_entries[0].reason, "pickup_only_matches_complete_order")

    def test_mw_order_with_pickup_and_destination_is_not_driver_report(self):
        raw = raw_event(
            "mw1",
            "MW市區單\n上車：新莊中原路323號\n目地：信義區松壽路20號",
            1000,
            "新莊中原路323號",
            "信義區松壽路20號",
        )

        parsed = self.parser.parse(raw)

        self.assertEqual(parsed.type, LineEventType.ORDER_CANDIDATE)

    def test_cross_message_fragments_stitch_into_one_order(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mw主群", "runtime", "default")
        head = self.parser.parse(raw_event(
            "head",
            "17:30\n[P_TAG]：南京東路三段303巷8-1號",
            1_000,
            "南京東路三段303巷8-1號",
            "",
        ))
        ctx = self.machine.transition(ctx, head).context

        stop = self.parser.parse(raw_event(
            "stop",
            "先到重慶昌吉街口載第二位旅客",
            2_000,
            "",
            "重慶昌吉街口載第二位旅客",
        ))
        ctx = self.machine.transition(ctx, stop).context

        dropoff = self.parser.parse(raw_event(
            "dropoff",
            "再到桃園市中壢區仁美里榮民南路466-1號",
            3_000,
            "",
            "桃園市中壢區仁美里榮民南路466-1號",
        ))
        result = self.machine.transition(ctx, dropoff)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.pickup_text, "南京東路三段303巷8-1號")
        self.assertEqual(order.dropoff_text, "桃園市中壢區仁美里榮民南路466-1號")
        self.assertIn("中途: 重慶昌吉街口載第二位旅客", order.remarks)
        self.assertIn("head", order.source_event_ids)
        self.assertIn("stop", order.source_event_ids)
        self.assertIn("dropoff", order.source_event_ids)

    def test_cross_message_fragment_without_unique_head_needs_review(self):
        ctx = GroupRuntimeContext("TEST999", "TEST999", "mw主群", "runtime", "default")
        fragment = self.parser.parse(raw_event(
            "orphan",
            "再到桃園市中壢區仁美里榮民南路466-1號",
            1_000,
            "",
            "桃園市中壢區仁美里榮民南路466-1號",
        ))
        result = self.machine.transition(ctx, fragment)

        self.assertEqual(len(result.context.active_orders), 0)
        self.assertEqual(result.actions[0].action_type, "NEEDS_REVIEW")
        self.assertEqual(result.audit_entries[0].reason, "cross_message_fragment_without_unique_head")

    def test_runtime_service_persists_active_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            message = "\n".join(
                [
                    "ShadowEvidence",
                    "ingest_sequence=1",
                    "order_id=order1",
                    "received_at=1000",
                    "group=MW主群",
                    "dispatcher=派單",
                    "source_quality=SOURCE_COMPLETE",
                    "selected_raw=上車：A\n目地：B",
                    "pickup=A",
                    "dropoff=B",
                    "final_decision=AUTO_CANDIDATE",
                ]
            )

            result = service.record_system_log(
                {"auth_code": "TEST999", "device_uid": "device1"},
                "SHADOW_EVIDENCE",
                message,
            )

            self.assertTrue(result["recorded"])
            self.assertEqual(result["event_type"], "ORDER_CANDIDATE")
            conn = service.repository.connect()
            try:
                count = conn.execute("SELECT COUNT(*) FROM runtime_order_states WHERE state='ACTIVE'").fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(count, 1)

    def test_foreground_order_evidence_updates_active_pool(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            result = service.record_system_log(
                client,
                "FOREGROUND_MESSAGE_EVIDENCE",
                foreground_order_message(
                    1_000,
                    "MK主群",
                    "阿夢",
                    "機場二航",
                    "中和興南",
                    "機場二航到中和興南 帶上樓 $900匯款",
                ),
            )

            self.assertTrue(result["recorded"])
            self.assertEqual(result["event_type"], "ORDER_CANDIDATE")
            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT pickup_text, dropoff_text, state FROM runtime_order_states"
                ).fetchone()
            finally:
                conn.close()
            self.assertIsNotNone(row)
            self.assertEqual(row["pickup_text"], "機場二航")
            self.assertEqual(row["dropoff_text"], "中和興南")
            self.assertEqual(row["state"], "ACTIVE")

    def test_foreground_claim_then_dispatch_marks_order_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            app_order_id = "ORD_MK_1316127089"

            service.record_system_log(
                client,
                "FOREGROUND_MESSAGE_EVIDENCE",
                foreground_order_message(
                    1_000,
                    "MK主群",
                    "阿夢",
                    "機場二航",
                    "中和興南",
                    "機場二航到中和興南 帶上樓 $900匯款",
                    order_id=app_order_id,
                ),
            )
            conn = service.repository.connect()
            try:
                runtime_id = conn.execute(
                    "SELECT order_id FROM runtime_order_states WHERE pickup_text='機場二航'"
                ).fetchone()["order_id"]
            finally:
                conn.close()

            service.record_system_log(
                client,
                "FOREGROUND_MESSAGE_EVIDENCE",
                foreground_claim_message(
                    70_000,
                    "MK主群",
                    "Steven",
                    "@阿夢 機場10",
                    app_order_id,
                    "機場二航",
                    "中和興南",
                ),
            )
            service.record_system_log(
                client,
                "FOREGROUND_MESSAGE_EVIDENCE",
                foreground_dispatch_message(
                    120_000,
                    "MK主群",
                    "阿夢",
                    "阿夢 : @Steven",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE order_id=?",
                    (runtime_id,),
                ).fetchone()["state"]
                reason = conn.execute(
                    "SELECT reason FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()
            finally:
                conn.close()
            self.assertEqual(state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertIsNotNone(reason)

    def test_repeated_pool_subset_refresh_removes_missing_orders(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            def record_pool(received_at, notification_key, selected_raw, rows, seq_base):
                for offset, (pickup, dropoff) in enumerate(rows):
                    message = shadow_message(
                        received_at,
                        notification_key,
                        pickup,
                        dropoff,
                        seq_base + offset,
                        selected_raw,
                    )
                    service.record_system_log(client, "SHADOW_EVIDENCE", message)

            full_pool = [
                ("林森北路410號", "桃園"),
                ("三重重新路三段50號", ""),
                ("萬華區西寧南路15號", ""),
            ]
            record_pool(1_000, "pool-1", "林森北路410號\n三重重新路三段50號\n萬華區西寧南路15號", full_pool, 1)
            record_pool(10_000, "pool-2", "林森北路410號\n三重重新路三段50號\n萬華區西寧南路15號", full_pool, 10)
            record_pool(20_000, "pool-3", "林森北路410號", [("林森北路410號", "桃園")], 20)
            service.finalize_stale_pools(now_ms=60_000)

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
                removed_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason LIKE 'order_disappeared_from_pool:%'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(states["林森北路410號"], "ACTIVE")
            self.assertEqual(states["三重重新路三段50號"], "DISAPPEARED")
            self.assertEqual(states["萬華區西寧南路15號"], "DISAPPEARED")
            self.assertEqual(removed_count, 2)

    def test_rolling_pool_reconciliation_uses_twenty_minute_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            def record_pool(received_at, notification_key, rows, seq_base):
                selected_raw = "\n".join(pickup for pickup, _ in rows)
                for offset, (pickup, dropoff) in enumerate(rows):
                    message = shadow_message(
                        received_at,
                        notification_key,
                        pickup,
                        dropoff,
                        seq_base + offset,
                        selected_raw,
                    )
                    service.record_system_log(client, "SHADOW_EVIDENCE", message)

            full_pool = [
                ("林森北路410號", "桃園"),
                ("三重重新路三段50號", ""),
                ("萬華區西寧南路15號", ""),
            ]
            record_pool(1_000, "rolling-pool-1", full_pool, 1)
            record_pool(8 * 60_000, "rolling-pool-2", full_pool, 10)
            record_pool(12 * 60_000, "rolling-pool-3", [("林森北路410號", "桃園")], 20)
            service.finalize_stale_pools(now_ms=(12 * 60_000) + 60_000)

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
            finally:
                conn.close()

            self.assertEqual(states["林森北路410號"], "ACTIVE")
            self.assertEqual(states["三重重新路三段50號"], "DISAPPEARED")
            self.assertEqual(states["萬華區西寧南路15號"], "DISAPPEARED")

    def test_mw_scene_complete_order_absorbs_condensed_pickup_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-complete",
                    "111臺北市士林區孔子大道",
                    "111臺北市士林區福志里中正路120之2號",
                    1,
                    "MW市區單\n上車●111臺北市士林區孔子大道\n目地：111臺北市士林區福志里中正路120之2號",
                    dispatcher="Aurora",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    30_000,
                    "mw-condensed",
                    "111臺北市士林區孔子大道",
                    "",
                    2,
                    "111臺北市士林區孔子大道",
                    dispatcher="Aurora",
                ),
            )

            conn = service.repository.connect()
            try:
                rows = conn.execute("SELECT pickup_text, dropoff_text, state FROM runtime_order_states").fetchall()
                merge_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='pickup_only_matches_complete_order'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["pickup_text"], "111臺北市士林區孔子大道")
            self.assertEqual(rows[0]["dropoff_text"], "111臺北市士林區福志里中正路120之2號")
            self.assertEqual(rows[0]["state"], "ACTIVE")
            self.assertEqual(merge_count, 1)

    def test_runtime_raw_split_integrated_gd_list_supports_later_dispatch_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"
            raw = (
                "G 2010土城青隆街226號⬇️ 敦化南路一段219 "
                "G 泰山貴子路67巷27號 "
                "G 汐止長興街二段4巷12弄4號 ⬇️西門 "
                "D 青島東路7號⬇️新店 "
                "D中和區景新街230號⬇️大安"
            )

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mgmd-integrated",
                    "青島東路7號",
                    "新店",
                    1,
                    raw,
                    group=group,
                    dispatcher="ㄉㄉ",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "Wen Yi 🌓",
                    "Wen Yi 🌓 : @ㄉㄉ 泰山20導15",
                    "",
                    "",
                    "",
                    match_status="MULTIPLE_RECENT_ORDERS",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "ㄉㄉ",
                    "ㄉㄉ : @Wen Yi 🌓",
                ),
            )

            conn = service.repository.connect()
            try:
                rows = conn.execute(
                    "SELECT pickup_text, state FROM runtime_order_states WHERE pickup_text LIKE '%泰山貴子路%'"
                ).fetchall()
                consumed = conn.execute(
                    "SELECT COUNT(*) FROM runtime_claim_evidence WHERE status='CONSUMED'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(consumed, 1)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_runtime_raw_split_accepts_colon_time_marker_for_loose_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"
            raw = (
                "G 21:00 五股工商路101號⬇️台北 "
                "G 永和厚德街99號⬇中山 "
                "D 2010蘆洲民族路331號⬇萬華"
            )

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mgmd-colon-time-integrated",
                    "五股工商路101號",
                    "台北",
                    1,
                    raw,
                    group=group,
                    dispatcher="ㄉㄉ",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "JVR-Jason(新光🎊張藝瀚)",
                    "JVR-Jason(新光🎊張藝瀚) : @ㄉㄉ 永和10",
                    "",
                    "",
                    "",
                    match_status="MULTIPLE_RECENT_ORDERS",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "ㄉㄉ",
                    "ㄉㄉ : @JVR-Jason(新光🎊張藝瀚)",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state, dropoff_text FROM runtime_order_states WHERE pickup_text='永和厚德街99號'"
                ).fetchone()
                consumed = conn.execute(
                    "SELECT COUNT(*) FROM runtime_claim_evidence WHERE status='CONSUMED'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertIsNotNone(row)
            self.assertEqual(row["dropoff_text"], "中山")
            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(consumed, 1)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_mw_scene_pool_subset_requires_same_dispatcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            full_rows = [
                ("林森北路410號", "桃園"),
                ("三重重新路三段50號", ""),
            ]

            for i, (pickup, dropoff) in enumerate(full_rows, start=1):
                service.record_system_log(
                    client,
                    "SHADOW_EVIDENCE",
                    shadow_message(1_000, "mw-pool-a", pickup, dropoff, i, "林森北路410號去桃園\n三重重新路三段50號", dispatcher="Aurora"),
                )
            for i, (pickup, dropoff) in enumerate(full_rows, start=10):
                service.record_system_log(
                    client,
                    "SHADOW_EVIDENCE",
                    shadow_message(10_000, "mw-pool-b", pickup, dropoff, i, "林森北路410號去桃園\n三重重新路三段50號", dispatcher="Aurora"),
                )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(20_000, "mw-pool-c", "林森北路410號", "桃園", 20, "林森北路410號去桃園", dispatcher="OtherDispatcher"),
            )
            service.finalize_stale_pools(now_ms=60_000)

            conn = service.repository.connect()
            try:
                removed_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_order_states WHERE state='DISAPPEARED'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(removed_count, 0)

    def test_mw_scene_truncated_subset_does_not_remove_orders(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            full_rows = [
                ("林森北路410號", "桃園"),
                ("三重重新路三段50號", ""),
            ]

            for i, (pickup, dropoff) in enumerate(full_rows, start=1):
                service.record_system_log(
                    client,
                    "SHADOW_EVIDENCE",
                    shadow_message(1_000, "mw-pool-a", pickup, dropoff, i, "林森北路410號去桃園\n三重重新路三段50號", dispatcher="Aurora"),
                )
            for i, (pickup, dropoff) in enumerate(full_rows, start=10):
                service.record_system_log(
                    client,
                    "SHADOW_EVIDENCE",
                    shadow_message(10_000, "mw-pool-b", pickup, dropoff, i, "林森北路410號去桃園\n三重重新路三段50號", dispatcher="Aurora"),
                )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    20_000,
                    "mw-pool-c",
                    "林森北路410號",
                    "桃園",
                    20,
                    "林森北路410",
                    dispatcher="Aurora",
                    source_quality="SOURCE_SUSPECTED_TRUNCATED",
                ),
            )
            service.finalize_stale_pools(now_ms=60_000)

            conn = service.repository.connect()
            try:
                removed_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_order_states WHERE state='DISAPPEARED'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(removed_count, 0)

    def test_same_pickup_repost_updates_existing_complete_order(self):
        first = self.parser.parse(raw_event(
            "repost-1",
            "pickup A to drop A",
            1_000,
            "pickup A",
            "drop A",
            group_name="group-a",
        ))
        ctx = GroupRuntimeContext("TEST999", "TEST999", first.raw.group_id, "runtime", "default")
        ctx = self.machine.transition(ctx, first).context

        second = self.parser.parse(raw_event(
            "repost-2",
            "pickup A to drop A detail",
            30_000,
            "pickup A",
            "drop A detail",
            group_name="group-a",
        ))
        result = self.machine.transition(ctx, second)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.pickup_text, "pickup A")
        self.assertEqual(order.dropoff_text, "drop A detail")
        self.assertIn("repost-1", order.source_event_ids)
        self.assertIn("repost-2", order.source_event_ids)
        self.assertEqual(result.audit_entries[0].reason, "same_pickup_repost_order_update")

    def test_route_letter_prefix_does_not_break_same_pickup_merge(self):
        first = self.parser.parse(raw_event(
            "prefix-1",
            "M 羅東中山西街46號 到三重區同安街",
            1_000,
            "M 羅東中山西街46號",
            "三重區同安街",
            group_name="group-a",
        ))
        ctx = GroupRuntimeContext("TEST999", "TEST999", first.raw.group_id, "runtime", "default")
        ctx = self.machine.transition(ctx, first).context

        second = self.parser.parse(raw_event(
            "prefix-2",
            "羅東中山西街46號 到三重區同安街",
            30_000,
            "羅東中山西街46號",
            "三重區同安街",
            group_name="group-a",
        ))
        result = self.machine.transition(ctx, second)

        self.assertEqual(len(result.context.active_orders), 1)
        order = next(iter(result.context.active_orders.values()))
        self.assertEqual(order.dropoff_text, "三重區同安街")
        self.assertIn("prefix-1", order.source_event_ids)
        self.assertIn("prefix-2", order.source_event_ids)

    def test_split_pool_items_share_pool_by_notification_source_not_raw_fragment(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(1_000, "pool-key", "R 中壢區新興里天祥三街20號", "", 1, "fragment A", group="group-a"),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(1_000, "pool-key", "M 羅東中山西街46號", "三重區同安街", 2, "fragment B", group="group-a"),
            )

            conn = service.repository.connect()
            try:
                pool_count = conn.execute("SELECT COUNT(*) FROM runtime_order_pools").fetchone()[0]
                item_count = conn.execute("SELECT COUNT(*) FROM runtime_order_pool_items").fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(pool_count, 1)
            self.assertEqual(item_count, 2)

    def test_immediate_order_ttl_expires_active_order_on_new_event(self):
        first = self.parser.parse(raw_event(
            "ttl-1",
            "pickup A to drop A",
            1_000,
            "pickup A",
            "drop A",
            group_name="group-a",
        ))
        ctx = GroupRuntimeContext("TEST999", "TEST999", first.raw.group_id, "runtime", "default")
        ctx = self.machine.transition(ctx, first).context

        later = self.parser.parse(raw_event(
            "ttl-2",
            "pickup B to drop B",
            1_000 + (21 * 60_000),
            "pickup B",
            "drop B",
            group_name="group-a",
        ))
        result = self.machine.transition(ctx, later)

        states = {order.pickup_text: order.state.value for order in result.updated_orders}
        self.assertEqual(states["pickup A"], "EXPIRED")
        self.assertEqual(states["pickup B"], "ACTIVE")
        self.assertEqual(len(result.context.active_orders), 1)
        self.assertEqual(next(iter(result.context.active_orders.values())).pickup_text, "pickup B")
        self.assertTrue(any(a.reason == "immediate_order_active_ttl_expired" for a in result.audit_entries))

    def test_runtime_service_ttl_sweep_expires_without_new_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(1_000, "ttl-pool", "pickup A", "drop A", 1, "pickup A to drop A", group="group-a"),
            )

            result = service.finalize_stale_pools(now_ms=1_000 + (21 * 60_000))

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='pickup A'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='immediate_order_active_ttl_expired:sweep'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "EXPIRED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["trigger"], "time_sweep")
            self.assertEqual(result["now_ms"], 1_000 + (21 * 60_000))
            self.assertEqual(result["expiry_audit_count"], 1)

    def test_time_sweep_finalizes_disappeared_order_without_new_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            def record_pool(received_at, notification_key, rows, seq_base):
                for offset, (pickup, dropoff) in enumerate(rows):
                    service.record_system_log(
                        client,
                        "SHADOW_EVIDENCE",
                        shadow_message(
                            received_at,
                            notification_key,
                            pickup,
                            dropoff,
                            seq_base + offset,
                            "pool",
                            group="group-a",
                        ),
                    )

            full_pool = [("pickup A", "drop A"), ("pickup B", "drop B")]
            record_pool(1_000, "pool-1", full_pool, 1)
            record_pool(10_000, "pool-2", full_pool, 10)
            record_pool(20_000, "pool-3", [("pickup B", "drop B")], 20)

            result = service.finalize_stale_pools(now_ms=60_000)

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
                disappeared_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason LIKE 'order_disappeared_from_pool:%'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(states["pickup A"], "DISAPPEARED")
            self.assertEqual(states["pickup B"], "ACTIVE")
            self.assertEqual(disappeared_count, 1)
            self.assertEqual(result["trigger"], "time_sweep")
            self.assertEqual(result["pool_audit_count"], 1)

    def test_attempt_record_user_clicked_marks_claim_attempted(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(1_000, "claim-pool", "pickup A", "drop A", 1, "pickup A to drop A", group="group-a"),
            )

            result = service.record_system_log(
                client,
                "ATTEMPT_RECORD",
                "event=user_clicked; attempt_id=ATT_1; order_id=ORD_group-a_1; received_at_ms=1000; "
                "grid_shown_at_ms=1100; user_clicked_at_ms=2500; group=group-a",
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='pickup A'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='claim_attempted_from_attempt_record'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "CLAIM_ATTEMPTED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["claim_audit_count"], 1)

    def test_claim_attempted_pool_disappearance_is_not_user_assigned(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            def record_pool(received_at, notification_key, rows, seq_base):
                for offset, (pickup, dropoff) in enumerate(rows):
                    service.record_system_log(
                        client,
                        "SHADOW_EVIDENCE",
                        shadow_message(received_at, notification_key, pickup, dropoff, seq_base + offset, "pool", group="group-a"),
                    )

            full_pool = [("pickup A", "drop A"), ("pickup B", "drop B")]
            record_pool(1_000, "pool-1", full_pool, 1)
            record_pool(10_000, "pool-2", full_pool, 10)
            conn = service.repository.connect()
            try:
                conn.execute(
                    "UPDATE runtime_order_states SET state='CLAIM_ATTEMPTED' WHERE pickup_text='pickup A'"
                )
                conn.commit()
            finally:
                conn.close()
            record_pool(20_000, "pool-3", [("pickup B", "drop B")], 20)
            service.finalize_stale_pools(now_ms=60_000)

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='pickup A'"
                ).fetchone()[0]
                audit_state = conn.execute(
                    "SELECT previous_state, next_state FROM runtime_audit_entries "
                    "WHERE reason LIKE 'order_disappeared_from_pool:%' AND order_id IN "
                    "(SELECT order_id FROM runtime_order_states WHERE pickup_text='pickup A')"
                ).fetchone()
            finally:
                conn.close()

            self.assertEqual(state, "DISAPPEARED")
            self.assertEqual(audit_state["previous_state"], "CLAIM_ATTEMPTED")
            self.assertEqual(audit_state["next_state"], "DISAPPEARED")

    def test_duplicate_claim_evidence_is_suppressed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-dup",
                    "林森北路410號",
                    "桃園",
                    1,
                    "林森北路410號去桃園",
                    group="group-a",
                    dispatcher="派單",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @派單 林森10",
                    "app-order-dup-1",
                    "林森北路410號",
                    "桃園",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_020,
                    "group-a",
                    "司機A",
                    "司機A : @派單 林森10",
                    "app-order-dup-1",
                    "林森北路410號",
                    "桃園",
                ),
            )

            conn = service.repository.connect()
            try:
                claim_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_claim_evidence WHERE app_order_id='app-order-dup-1'"
                ).fetchone()[0]
                duplicate_audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_duplicate_suppressed'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(claim_count, 1)
            self.assertEqual(duplicate_audit_count, 1)

    def test_dispatch_mention_after_unique_claim_marks_order_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-1",
                    "林森北路410號",
                    "桃園",
                    1,
                    "林森北路410號去桃園",
                    group="group-a",
                    dispatcher="派單",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @派單 林森10",
                    "app-order-1-1",
                    "林森北路410號",
                    "桃園",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "派單",
                    "派單 : @司機A 派",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='林森北路410號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-1-1'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(claim_status, "CONSUMED")
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_multi_driver_dispatch_consumes_each_unique_order_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-a",
                    "中山區南京東路二段137號",
                    "板橋區文化路一段146號",
                    1,
                    "中山區南京東路二段137號 目地：板橋區文化路一段146號",
                    group="group-a",
                    dispatcher="Aurora",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_100,
                    "app-order-b",
                    "五股五福路91號",
                    "板橋",
                    2,
                    "五股五福路91號 目地：板橋",
                    group="group-a",
                    dispatcher="Aurora",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "祥哥",
                    "祥哥 : 中山10",
                    "app-order-a-1",
                    "中山區南京東路二段137號",
                    "板橋區文化路一段146號",
                    match_status="UNIQUE_KEYWORD_ORDER",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_100,
                    "group-a",
                    "Norlen諾林",
                    "Norlen諾林 : 五股15",
                    "app-order-b-2",
                    "五股五福路91號",
                    "板橋",
                    match_status="UNIQUE_KEYWORD_ORDER",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "Aurora",
                    "Aurora : @祥哥 @Norlen諾林 派",
                ),
            )

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
                consumed_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_claim_evidence WHERE status='CONSUMED'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
                ambiguous_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason LIKE 'dispatch_mention_ambiguous_claims:%'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(states["中山區南京東路二段137號"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(states["五股五福路91號"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(consumed_count, 2)
            self.assertEqual(audit_count, 2)
            self.assertEqual(ambiguous_count, 0)
            self.assertEqual(result["dispatch_audit_count"], 2)

    def test_mw_no_mention_multi_driver_dispatch_uses_unique_claim_keyword_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-tianjin",
                    "天津56號",
                    "新莊區中港路497號",
                    1,
                    "MW市區單\nLine名字：A\n上車●天津56號\n目地：新莊區中港路497號",
                    group=group,
                    dispatcher="Aurora",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_100,
                    "mw-nanchang",
                    "中正區南昌路一段55號",
                    "板橋",
                    2,
                    "MW市區單\nLine名字：B\n上車●中正區南昌路一段55號\n目地：板橋",
                    group=group,
                    dispatcher="Aurora",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "華nissan。。",
                    "華nissan。。 : 天津街10",
                    "",
                    "",
                    "",
                    match_status="MULTIPLE_RECENT_ORDERS",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "Aurora",
                    "Aurora : @華nissan。。 @James 派︎ 🎶",
                ),
            )

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
                consumed_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_claim_evidence WHERE status='CONSUMED'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(states["天津56號"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(states["中正區南昌路一段55號"], "ACTIVE")
            self.assertEqual(consumed_count, 1)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_long_dispatcher_mention_reservation_claim_matches_order_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            dispatcher = "MG MD韓 5/2徵司機 買賣車找我"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-long-dispatcher",
                    "臺北市大安區忠孝東路四段2號",
                    "板橋金門街",
                    1,
                    "MG 21:30 上車地點：臺北市大安區忠孝東路四段2號 下車地點：板橋金門街",
                    group="group-a",
                    dispatcher=dispatcher,
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "Leo",
                    f"@{dispatcher} 忠孝東路，預約2130抵達（東方大廈）",
                    "",
                    "",
                    "",
                    match_status="MULTIPLE_RECENT_ORDERS",
                ),
            )
            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    dispatcher,
                    f"{dispatcher} : @Leo",
                ),
            )

            conn = service.repository.connect()
            try:
                order_state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='臺北市大安區忠孝東路四段2號'"
                ).fetchone()[0]
                claim_row = conn.execute(
                    "SELECT status, runtime_order_id FROM runtime_claim_evidence WHERE driver_display_name='Leo'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(order_state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_row["status"], "CONSUMED")
            self.assertTrue(claim_row["runtime_order_id"])
            self.assertEqual(audit_count, 1)

    def test_driver_status_report_is_not_recorded_as_claim_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-status-report",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                    1,
                    "上車淡水沙崙路一段133號\n下車三重長榮路8號",
                    group="group-a",
                    dispatcher="Angel",
                ),
            )
            result = service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @Angel 客下8.2/230 謝派",
                    "app-order-status-report-1",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                ),
            )

            conn = service.repository.connect()
            try:
                claim_count = conn.execute("SELECT COUNT(*) FROM runtime_claim_evidence").fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_ignored_non_claim_reply'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(claim_count, 0)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["claim_evidence_audit_count"], 1)

    def test_dispatch_status_followup_does_not_consume_pending_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-status-followup",
                    "林森北路410號",
                    "桃園",
                    1,
                    "林森北路410號去桃園",
                    group="group-a",
                    dispatcher="派單",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @派單 林森10",
                    "app-order-status-followup-1",
                    "林森北路410號",
                    "桃園",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "派單",
                    "派單 : @司機A 客上",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='林森北路410號'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-status-followup-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_non_dispatch_followup'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ACTIVE")
            self.assertEqual(claim_status, "PENDING")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_car_card_reminder_does_not_consume_pending_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-card-reminder",
                    "永吉路30巷1號",
                    "板橋",
                    1,
                    "上車永吉路30巷1號\n下車板橋",
                    group="group-a",
                    dispatcher="Aurora",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "Kevin 古舜文",
                    "Kevin 古舜文 : 永吉路 準",
                    "app-order-card-reminder-1",
                    "永吉路30巷1號",
                    "板橋",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "Aurora",
                    "Aurora : @Kevin 古舜文 車卡趕快更新",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='永吉路30巷1號'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-card-reminder-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_non_dispatch_followup'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ACTIVE")
            self.assertEqual(claim_status, "PENDING")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_address_arrival_report_is_not_recorded_as_claim_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            result = service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @PEI 新莊中原路518號到",
                    "",
                    "",
                    "",
                    match_status="NO_RECENT_ORDER",
                ),
            )

            conn = service.repository.connect()
            try:
                claim_count = conn.execute("SELECT COUNT(*) FROM runtime_claim_evidence").fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_ignored_non_claim_reply'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(claim_count, 0)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["claim_evidence_audit_count"], 1)

    def test_dispatch_photo_or_question_followup_does_not_consume_pending_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-photo-followup",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                    1,
                    "上車淡水沙崙路一段133號\n下車三重長榮路8號",
                    group="group-a",
                    dispatcher="Chloe",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "輕鬆小品",
                    "輕鬆小品 : @Chloe 淡水10",
                    "app-order-photo-followup-1",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "Chloe",
                    "Chloe : @輕鬆小品 拍照",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='淡水沙崙路一段133號'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-photo-followup-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_non_dispatch_followup'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ACTIVE")
            self.assertEqual(claim_status, "PENDING")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_long_dispatcher_display_name_with_spaces_matches_claim_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            dispatcher = "MG MD韓 5/2徵司機 買賣車找我"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-long-dispatcher",
                    "板橋中山路一段29號",
                    "淡水",
                    1,
                    "上車板橋中山路一段29號\n下車淡水",
                    group="group-a",
                    dispatcher=dispatcher,
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "小香風",
                    f"小香風 : @{dispatcher} 板橋15",
                    "app-order-long-dispatcher-1",
                    "板橋中山路一段29號",
                    "淡水",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    dispatcher,
                    f"{dispatcher} : @小香風",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='板橋中山路一段29號'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-long-dispatcher-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_status, "CONSUMED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_ascii_driver_name_prefix_does_not_match_longer_mention_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "group-a"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-jason",
                    "土城青隆街226號",
                    "敦化南路一段219",
                    1,
                    "G 土城青隆街226號⬇️敦化南路一段219",
                    group=group,
                    dispatcher="ㄉㄉ",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_100,
                    "app-order-jason-chen",
                    "基隆路二段115號",
                    "新店",
                    2,
                    "G 基隆路二段115號⬇️新店",
                    group=group,
                    dispatcher="ㄉㄉ",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "Jason",
                    "@ㄉㄉ 土城15",
                    "app-order-jason-1",
                    "土城青隆街226號",
                    "敦化南路一段219",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_100,
                    group,
                    "Jason Chen",
                    "@ㄉㄉ 基隆20",
                    "app-order-jason-chen-2",
                    "基隆路二段115號",
                    "新店",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "ㄉㄉ",
                    "ㄉㄉ : @Jason Chen",
                ),
            )

            conn = service.repository.connect()
            try:
                rows = {
                    row["driver_display_name"]: row["status"]
                    for row in conn.execute(
                        "SELECT driver_display_name, status FROM runtime_claim_evidence"
                    ).fetchall()
                }
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(rows["Jason"], "PENDING")
            self.assertEqual(rows["Jason Chen"], "CONSUMED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_no_target_claim_with_resolved_order_can_be_dispatched_by_assignment_cue(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-no-target-claim",
                    "南京東路四段11號",
                    "新莊五工三路",
                    1,
                    "MW市區單\n上車●南京東路四段11號\n目地：新莊五工三路",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "玥",
                    "玥 : 南京東路10",
                    "mw-no-target-claim-1",
                    "南京東路四段11號",
                    "新莊五工三路",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "樹林",
                    "樹林 : @玥 派",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='南京東路四段11號'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='mw-no-target-claim-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_status, "CONSUMED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_short_chat_after_mention_does_not_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "short-chat-order",
                    "板橋中山路一段29號",
                    "淡水",
                    1,
                    "上車板橋中山路一段29號\n下車淡水",
                    group="group-a",
                    dispatcher="韓",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "小香風",
                    "小香風 : @韓 板橋15",
                    "short-chat-order-1",
                    "板橋中山路一段29號",
                    "淡水",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "韓",
                    "韓 : @小香風 有",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='板橋中山路一段29號'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='short-chat-order-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_non_dispatch_followup'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ACTIVE")
            self.assertEqual(claim_status, "PENDING")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_foreground_ui_sender_noise_is_not_recorded_as_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"

            result = service.record_system_log(
                client,
                "FOREGROUND_MESSAGE_EVIDENCE",
                foreground_claim_message(
                    2_000,
                    group,
                    "PEI的個人圖片",
                    "@PEI 三重15",
                    "",
                    "",
                    "",
                ),
            )

            conn = service.repository.connect()
            try:
                claim_count = conn.execute("SELECT COUNT(*) FROM runtime_claim_evidence").fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_ignored_invalid_sender'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(claim_count, 0)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["claim_evidence_audit_count"], 1)

    def test_foreground_ui_dispatch_noise_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"

            result = service.record_system_log(
                client,
                "FOREGROUND_MESSAGE_EVIDENCE",
                foreground_dispatch_message(
                    3_000,
                    group,
                    group,
                    f"{group} : @PEI 輸入您的訊息",
                ),
            )

            conn = service.repository.connect()
            try:
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_invalid_sender_or_ui_noise'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_ed_scene_nanjing_bid_then_dispatch_marks_order_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🌈E.D天天 & D.H淡海🌊 & TR🎡主群"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-ed-nanjing",
                    "南京東路二段108號",
                    "蘆竹區南崁路一段369號",
                    1,
                    "上車南京東路二段108號\n下車蘆竹區南崁路一段369號",
                    group=group,
                    dispatcher="雨結",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "諺..諺",
                    "諺..諺 : @雨結 南京10",
                    "app-order-ed-nanjing-1",
                    "南京東路二段108號",
                    "蘆竹區南崁路一段369號",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "雨結",
                    "雨結 : @諺..諺",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='南京東路二段108號'"
                ).fetchone()
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-ed-nanjing-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_status, "CONSUMED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_mention_requires_claim_target_dispatcher_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-scope",
                    "林森北路410號",
                    "桃園",
                    1,
                    "林森北路410號去桃園",
                    group="group-a",
                    dispatcher="派單A",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @派單A 林森10",
                    "app-order-scope-1",
                    "林森北路410號",
                    "桃園",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "派單B",
                    "派單B : @司機A 派",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='林森北路410號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_no_dispatcher_scoped_claim'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-scope-1'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ACTIVE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(claim_status, "PENDING")
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_mw_no_mention_claim_uses_order_source_dispatcher_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-daijia",
                    "樹林大安路542號",
                    "三重",
                    1,
                    "🚘MW代駕服務\nLine名字：思\n上車●樹林大安路542號\n目地：三重",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "uncle",
                    "uncle : 樹林15",
                    "mw-daijia-1",
                    "樹林大安路542號",
                    "三重",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "ZHEN",
                    "ZHEN : @uncle 派代駕",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='樹林大安路542號'"
                ).fetchone()
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='mw-daijia-1'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_status, "CONSUMED")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_unresolved_claim_can_be_resolved_by_dispatch_scope_and_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "MW主群"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-loose",
                    "林森北路410號",
                    "桃園",
                    1,
                    "MW市區單\n上車●林森北路410號\n目地：桃園",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    400_000,
                    group,
                    "阿信",
                    "阿信 : 林森10",
                    "",
                    "",
                    "",
                    match_status="NO_RECENT_ORDER",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    410_000,
                    group,
                    "ZHEN",
                    "ZHEN : @阿信 派",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='林森北路410號'"
                ).fetchone()
                claim_row = conn.execute(
                    "SELECT status, runtime_order_id FROM runtime_claim_evidence WHERE driver_display_name='阿信'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_row["status"], "CONSUMED")
            self.assertTrue(claim_row["runtime_order_id"])
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_loose_claim_with_explicit_dispatcher_target_can_resolve_without_source_sender_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "group-a"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "loose-source-alias",
                    "板橋中山路一段29號",
                    "淡水",
                    1,
                    "上車：板橋中山路一段29號 下車：淡水",
                    group=group,
                    dispatcher="OrderRelay",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "司機A",
                    "司機A : @Anna 板橋15",
                    "",
                    "",
                    "",
                    match_status="MULTIPLE_RECENT_ORDERS",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "Anna",
                    "Anna : @司機A",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='板橋中山路一段29號'"
                ).fetchone()
                claim_row = conn.execute(
                    "SELECT status, runtime_order_id FROM runtime_claim_evidence WHERE driver_display_name='司機A'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_row["status"], "CONSUMED")
            self.assertTrue(claim_row["runtime_order_id"])
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_claim_can_override_expired_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "group-a"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "expired-dispatch",
                    "長安東路一段23號",
                    "文化二路一段96巷8號",
                    1,
                    "上車●長安東路一段23號\n目地：文化二路一段96巷8號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "阿信",
                    "阿信 : @ZHEN 長安10",
                    "expired-dispatch-1",
                    "長安東路一段23號",
                    "文化二路一段96巷8號",
                ),
            )
            conn = service.repository.connect()
            try:
                conn.execute(
                    "UPDATE runtime_order_states SET state='EXPIRED' WHERE pickup_text='長安東路一段23號'"
                )
                conn.commit()
            finally:
                conn.close()

            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "ZHEN",
                    "ZHEN : @阿信 派",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='長安東路一段23號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_claim_sequence_score_matches_partial_driver_mention(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "group-a"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-steven",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                    1,
                    "上車淡水沙崙路一段133號\n下車三重長榮路8號",
                    group=group,
                    dispatcher="Angel",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "Steven的車",
                    "Steven的車 : @Angel 江南10分",
                    "app-order-steven-1",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "Angel",
                    "Angel : @Steven",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='淡水沙崙路一段133號'"
                ).fetchone()
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-steven-1'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim_status, "CONSUMED")
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_mention_user_tag_after_attempt_marks_trip_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-user",
                    "淡水沙崙路一段133號",
                    "三重長榮路8號",
                    1,
                    "上車 淡水沙崙路一段133號 江南大宅 下車 三重長榮路8號",
                    group="group-a",
                    dispatcher="Angel",
                ),
            )
            service.record_system_log(
                client,
                "ATTEMPT_RECORD",
                "event=user_clicked; attempt_id=ATT_1; order_id=app-order-user-1; received_at_ms=1000; "
                "grid_shown_at_ms=1100; user_clicked_at_ms=2500; group=group-a",
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "Angel",
                    "Angel : @Johnny 到標",
                    user_tag="Johnny",
                    mentions_user_tag=True,
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT order_id, state FROM runtime_order_states WHERE pickup_text='淡水沙崙路一段133號'"
                ).fetchone()
                trip_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_trip_sessions WHERE order_id=? AND state='IN_TRIP_CHECK'",
                    (row["order_id"],),
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_user_tag_after_claim_attempt'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "IN_TRIP_CHECK")
            self.assertEqual(trip_count, 1)
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_mention_cancel_reminder_marks_order_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "app-order-2",
                    "林森北路410號",
                    "桃園",
                    1,
                    "林森北路410號去桃園",
                    group="group-a",
                    dispatcher="派單",
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @派單 林森10",
                    "app-order-2-1",
                    "林森北路410號",
                    "桃園",
                ),
            )
            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    "group-a",
                    "派單",
                    "派單 : @司機A 取消，客人改時間",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='林森北路410號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_cancel_change_or_reminder'"
                ).fetchone()[0]
                claim_cancel_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_cancelled_by_notice'"
                ).fetchone()[0]
                claim_status = conn.execute(
                    "SELECT status FROM runtime_claim_evidence WHERE app_order_id='app-order-2-1'"
                ).fetchone()[0]
                order_cancel_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_order_cancelled_by_notice'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(claim_cancel_count, 1)
            self.assertEqual(order_cancel_count, 1)
            self.assertEqual(claim_status, "CANCELLED")

    def test_dispatch_type_keyword_without_claim_does_not_remove_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-daijia",
                    "樹林大安路542號",
                    "三重",
                    1,
                    "🚘MW代駕服務\nLine名字：思\n上車●樹林大安路542號\n目地：三重",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_500,
                    "mw-city",
                    "復興南路二段127號",
                    "中坡北路92號",
                    1,
                    "MW市區單\nLine名字：好\n上車●復興南路二段127號\n目地：中坡北路92號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    200_000,
                    "mw-daijia-pickup-only",
                    "樹林大安路542號",
                    "",
                    1,
                    "🚘MW代駕服務\nLine名字：思\n上車●樹林大安路542號\n目地：",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    205_000,
                    group,
                    "ZHEN",
                    "ZHEN : @uncle 派代駕",
                ),
            )

            conn = service.repository.connect()
            try:
                daijia_assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_order_states WHERE pickup_text='樹林大安路542號' AND state='ASSIGNED_OR_UNAVAILABLE'"
                ).fetchone()[0]
                city = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='復興南路二段127號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_no_recent_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(daijia_assigned_count, 0)
            self.assertEqual(city["state"], "ACTIVE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_without_claim_and_without_assignment_cue_does_not_remove_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-city",
                    "長安東路一段23號",
                    "文化二路一段96巷8號",
                    1,
                    "MW市區單\nLine名字：彤\n上車●長安東路一段23號\n目地：文化二路一段96巷8號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    2_000,
                    group,
                    "ZHEN",
                    "ZHEN : @阿信",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='長安東路一段23號'"
                ).fetchone()
                no_claim_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_no_recent_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ACTIVE")
            self.assertEqual(no_claim_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_assignment_without_claim_does_not_remove_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-city-single",
                    "長安東路一段23號",
                    "文化二路一段96巷8號",
                    1,
                    "MW市區單\nLine名字：彤\n上車●長安東路一段23號\n目地：文化二路一段96巷8號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    2_000,
                    group,
                    "ZHEN",
                    "ZHEN : @阿信 派 幫我折抵60",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='長安東路一段23號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_no_recent_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ACTIVE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_assignment_without_claim_keeps_recent_orders_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "🈲MW主群派單🈲聊天收回訊息"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mw-old",
                    "新生北路三段64號",
                    "",
                    1,
                    "MW市區單\n上車●新生北路三段64號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    500_000,
                    "mw-old-repost",
                    "新生北路三段64號",
                    "",
                    2,
                    "MW市區單\n上車●新生北路三段64號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    505_000,
                    "mw-fresh",
                    "平鎮環南路二段27號",
                    "",
                    3,
                    "MW市區單\n上車●平鎮環南路二段27號",
                    group=group,
                    dispatcher="ZHEN",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    506_000,
                    group,
                    "ZHEN",
                    "ZHEN : @荷包Damn 🥚 派",
                ),
            )

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
                assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_unique_recent_order_without_claim'"
                ).fetchone()[0]
                no_claim_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_no_recent_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(states["新生北路三段64號"], "ACTIVE")
            self.assertEqual(states["平鎮環南路二段27號"], "ACTIVE")
            self.assertEqual(assigned_count, 0)
            self.assertEqual(no_claim_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_dispatch_assignment_followup_without_claim_does_not_remove_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mgmd-single",
                    "新莊思源路192巷40號",
                    "三重正義北路131號",
                    1,
                    "代駕 上車：新莊思源路192巷40號 下車：三重正義北路131號",
                    group=group,
                    dispatcher="ㄅ",
                ),
            )
            result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    2_000,
                    group,
                    "ㄅ",
                    "ㄅ : @奇犽 要改0620準ㄇ",
                ),
            )

            conn = service.repository.connect()
            try:
                row = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='新莊思源路192巷40號'"
                ).fetchone()
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_cancel_change_or_reminder'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(row["state"], "ACTIVE")
            self.assertEqual(audit_count, 1)
            self.assertEqual(result["dispatch_audit_count"], 1)

    def test_claim_evidence_backend_matches_multiple_recent_orders_by_bid_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "order-a",
                    "忠孝東路四段197號",
                    "松山區敦化南路一段21號",
                    1,
                    "上車：忠孝東路四段197號 下車：松山區敦化南路一段21號",
                    group=group,
                    dispatcher="Anna",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_100,
                    "order-b",
                    "新北市汐止區茄福街128巷口",
                    "",
                    2,
                    "上車：新北市汐止區茄福街128巷口",
                    group=group,
                    dispatcher="Anna",
                ),
            )

            claim_result = service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                "; ".join(
                    [
                        "classification=SUSPECTED_DRIVER_CLAIM",
                        "claim_kind=MENTION_ROUTE_OR_ETA",
                        "match_status=MULTIPLE_RECENT_ORDERS",
                        f"group={group}",
                        "reply_sender=小傑",
                        "reply_received_at_ms=2000",
                        "reply_text=小傑 : @Anna 忠孝15",
                        "bid_keyword=忠孝",
                        "matched_order_id=",
                    ]
                ),
            )
            dispatch_result = service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "Anna",
                    "Anna : @小傑",
                ),
            )

            conn = service.repository.connect()
            try:
                states = {
                    row["pickup_text"]: row["state"]
                    for row in conn.execute(
                        "SELECT pickup_text, state FROM runtime_order_states"
                    ).fetchall()
                }
                backend_match_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_backend_matched:unique_bid_keyword'"
                ).fetchone()[0]
                assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(states["忠孝東路四段197號"], "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(states["新北市汐止區茄福街128巷口"], "ACTIVE")
            self.assertEqual(backend_match_count, 1)
            self.assertEqual(assigned_count, 1)
            self.assertEqual(claim_result["claim_evidence_audit_count"], 1)
            self.assertEqual(dispatch_result["dispatch_audit_count"], 1)

    def test_claim_evidence_backend_does_not_match_ambiguous_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"

            for seq, pickup in enumerate(["忠孝東路四段197號", "忠孝東路五段68號"], start=1):
                service.record_system_log(
                    client,
                    "SHADOW_EVIDENCE",
                    shadow_message(
                        1_000 + seq,
                        f"order-{seq}",
                        pickup,
                        "",
                        seq,
                        f"上車：{pickup}",
                        group=group,
                        dispatcher="Anna",
                    ),
                )

            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                "; ".join(
                    [
                        "classification=SUSPECTED_DRIVER_CLAIM",
                        "claim_kind=MENTION_ROUTE_OR_ETA",
                        "match_status=MULTIPLE_RECENT_ORDERS",
                        f"group={group}",
                        "reply_sender=小傑",
                        "reply_received_at_ms=2000",
                        "reply_text=小傑 : @Anna 忠孝15",
                        "bid_keyword=忠孝",
                        "matched_order_id=",
                    ]
                ),
            )

            conn = service.repository.connect()
            try:
                unresolved_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason LIKE 'runtime_claim_evidence_unresolved:%'"
                ).fetchone()[0]
                claim_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_claim_evidence"
                ).fetchone()[0]
                loose_claim = conn.execute(
                    "SELECT status, runtime_order_id, app_order_id FROM runtime_claim_evidence"
                ).fetchone()
            finally:
                conn.close()

            self.assertEqual(unresolved_count, 1)
            self.assertEqual(claim_count, 1)
            self.assertEqual(loose_claim["status"], "PENDING")
            self.assertIsNone(loose_claim["runtime_order_id"])
            self.assertTrue(loose_claim["app_order_id"].startswith("LOOSE:"))

    def test_claim_evidence_backend_matches_pickup_dropoff_keyword_combo(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "order-a",
                    "忠孝東路四段201號",
                    "淡水",
                    1,
                    "上車：忠孝東路四段201號 下車：淡水",
                    group=group,
                    dispatcher="Anna",
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_100,
                    "order-b",
                    "忠孝東路四段270號",
                    "中山區",
                    2,
                    "上車：忠孝東路四段270號 下車：中山區",
                    group=group,
                    dispatcher="Anna",
                ),
            )

            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                "; ".join(
                    [
                        "classification=SUSPECTED_DRIVER_CLAIM",
                        "claim_kind=MENTION_ROUTE_OR_ETA",
                        "match_status=MULTIPLE_RECENT_ORDERS",
                        f"group={group}",
                        "reply_sender=司機A",
                        "reply_received_at_ms=2000",
                        "reply_text=司機A : @Anna 忠孝淡水10",
                        "bid_keyword=忠孝淡水",
                        "matched_order_id=",
                    ]
                ),
            )

            conn = service.repository.connect()
            try:
                claim = conn.execute(
                    "SELECT runtime_order_id, pickup_text, dropoff_text FROM runtime_claim_evidence"
                ).fetchone()
                backend_match_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='runtime_claim_evidence_backend_matched:unique_bid_pickup_dropoff_keyword'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertIsNotNone(claim)
            self.assertEqual(claim["pickup_text"], "忠孝東路四段201號")
            self.assertEqual(claim["dropoff_text"], "淡水")
            self.assertEqual(backend_match_count, 1)

    def test_loose_claim_strips_multitoken_dispatcher_mention_before_keyword_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "「主」Ⓜ️MK×𝓚𝓚×𝙔𝙊𝙔𝙊"
            dispatcher = "Gk🤡夜色🌛Mk Ⓜ️加群找我"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "order-a",
                    "板橋中山路一段29號",
                    "淡水",
                    1,
                    "上車：板橋中山路一段29號 下車：淡水",
                    group=group,
                    dispatcher=dispatcher,
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                "; ".join(
                    [
                        "classification=SUSPECTED_DRIVER_CLAIM",
                        "claim_kind=MENTION_ROUTE_OR_ETA",
                        "match_status=MULTIPLE_RECENT_ORDERS",
                        f"group={group}",
                        "reply_sender=阿利",
                        "reply_received_at_ms=2000",
                        f"reply_text=阿利 : @{dispatcher} 板橋10",
                        "bid_keyword=板橋",
                        "matched_order_id=",
                    ]
                ),
            )
            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    dispatcher,
                    f"{dispatcher} : @阿利",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='板橋中山路一段29號'"
                ).fetchone()["state"]
                assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(assigned_count, 1)

    def test_loose_claim_resolves_duplicate_repost_keyword_cluster(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"
            dispatcher = "皮皮發"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "order-a",
                    "新莊榮華路二段8-10號",
                    "松山",
                    1,
                    "上車：新莊榮華路二段8-10號 下車：松山",
                    group=group,
                    dispatcher=dispatcher,
                ),
            )
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_100,
                    "order-b",
                    "榮華路二段8-10號",
                    "松山區松基里民生東路三段122號",
                    2,
                    "上車：榮華路二段8-10號 下車：松山區松基里民生東路三段122號",
                    group=group,
                    dispatcher=dispatcher,
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                "; ".join(
                    [
                        "classification=SUSPECTED_DRIVER_CLAIM",
                        "claim_kind=MENTION_ROUTE_OR_ETA",
                        "match_status=MULTIPLE_RECENT_ORDERS",
                        f"group={group}",
                        "reply_sender=JINN",
                        "reply_received_at_ms=2000",
                        "reply_text=JINN : @皮皮發 榮華路10",
                        "bid_keyword=榮華路",
                        "matched_order_id=",
                    ]
                ),
            )
            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    dispatcher,
                    "皮皮發 : @JINN",
                ),
            )

            conn = service.repository.connect()
            try:
                assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_order_states WHERE state='ASSIGNED_OR_UNAVAILABLE'"
                ).fetchone()[0]
                audit_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(assigned_count, 1)
            self.assertEqual(audit_count, 1)

    def test_dispatch_can_close_removed_order_when_claim_already_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"
            dispatcher = "Anna"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "order-a",
                    "台北京站門口",
                    "淡水",
                    1,
                    "上車：台北京站門口 下車：淡水",
                    group=group,
                    dispatcher=dispatcher,
                ),
            )
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "Jacky Chen-Car",
                    "@Anna 台北京站門口 10",
                    "order-a-1",
                    "台北京站門口",
                    "淡水",
                ),
            )
            conn = service.repository.connect()
            try:
                conn.execute(
                    """
                    UPDATE runtime_order_states
                    SET state='REMOVED', last_updated_at_ms=2500
                    WHERE pickup_text='台北京站門口'
                    """
                )
                conn.commit()
            finally:
                conn.close()

            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    dispatcher,
                    "Anna : @Jacky Chen-Car",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='台北京站門口'"
                ).fetchone()["state"]
                assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(assigned_count, 1)

    def test_dispatch_resolves_loose_claim_against_disappeared_order_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            client = {"auth_code": "TEST999", "device_uid": "device1"}
            group = "【主】MG&MD 🈲聊"
            dispatcher = "Anna"

            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "order-a",
                    "台北京站門口",
                    "淡水",
                    1,
                    "上車：台北京站門口 下車：淡水",
                    group=group,
                    dispatcher=dispatcher,
                ),
            )
            conn = service.repository.connect()
            try:
                conn.execute(
                    """
                    UPDATE runtime_order_states
                    SET state='DISAPPEARED', last_updated_at_ms=120000
                    WHERE pickup_text='台北京站門口'
                    """
                )
                conn.commit()
            finally:
                conn.close()

            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                "; ".join(
                    [
                        "classification=SUSPECTED_DRIVER_CLAIM",
                        "claim_kind=MENTION_ROUTE_OR_ETA",
                        "match_status=NO_RECENT_ORDER",
                        f"group={group}",
                        "reply_sender=Jacky Chen-Car",
                        "reply_received_at_ms=450000",
                        "reply_text=@Anna 京站10",
                        "bid_keyword=京站",
                        "matched_order_id=",
                    ]
                ),
            )
            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    480_000,
                    group,
                    dispatcher,
                    "Anna : @Jacky Chen-Car",
                ),
            )

            conn = service.repository.connect()
            try:
                state = conn.execute(
                    "SELECT state FROM runtime_order_states WHERE pickup_text='台北京站門口'"
                ).fetchone()["state"]
                claim = conn.execute(
                    "SELECT status, runtime_order_id FROM runtime_claim_evidence WHERE driver_display_name='Jacky Chen-Car'"
                ).fetchone()
                assigned_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_audit_entries WHERE reason='dispatch_mention_correlated_to_unique_claim'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(state, "ASSIGNED_OR_UNAVAILABLE")
            self.assertEqual(claim["status"], "CONSUMED")
            self.assertTrue(claim["runtime_order_id"])
            self.assertEqual(assigned_count, 1)

    def test_runtime_event_is_committed_even_when_processing_fails(self):
        class FailingParser:
            def parse(self, raw):
                raise RuntimeError("forced parser failure")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            service.parser = FailingParser()
            client = {"auth_code": "TEST999", "device_uid": "device1"}

            result = service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    "group-a",
                    "司機A",
                    "司機A : @派單 林森10",
                    "app-order-1",
                    "林森北路410號",
                    "桃園",
                ),
            )

            conn = service.repository.connect()
            try:
                runtime_event_count = conn.execute(
                    "SELECT COUNT(*) FROM runtime_events WHERE tag='CLAIM_REPLY_EVIDENCE'"
                ).fetchone()[0]
                claim_count = conn.execute("SELECT COUNT(*) FROM runtime_claim_evidence").fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(runtime_event_count, 1)
            self.assertEqual(claim_count, 0)
            self.assertIn("forced parser failure", result["processing_error"])

    def test_same_group_same_order_is_isolated_by_tenant(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "runtime.db")
            service = RuntimeContextService(db_path)
            group = "MW主群"
            pickup = "中山區南京東路二段137號"
            dropoff = "板橋區文化路一段146號"
            raw = "MW市區單\n上車●中山區南京東路二段137號\n目地：板橋區文化路一段146號"

            service.record_system_log(
                {"auth_code": "TENANT_A", "device_uid": "device-a"},
                "SHADOW_EVIDENCE",
                shadow_message(1_000, "same-notification", pickup, dropoff, 1, raw, group=group),
            )
            service.record_system_log(
                {"auth_code": "TENANT_B", "device_uid": "device-b"},
                "SHADOW_EVIDENCE",
                shadow_message(1_100, "same-notification", pickup, dropoff, 1, raw, group=group),
            )

            conn = service.repository.connect()
            try:
                rows = conn.execute(
                    """
                    SELECT tenant_id, order_id, source_event_ids_json
                    FROM runtime_order_states
                    WHERE group_name = ?
                    ORDER BY tenant_id
                    """,
                    (group,),
                ).fetchall()
                audit_rows = conn.execute(
                    """
                    SELECT reason, COUNT(*) AS count
                    FROM runtime_audit_entries
                    GROUP BY reason
                    """
                ).fetchall()
            finally:
                conn.close()

            self.assertEqual([row["tenant_id"] for row in rows], ["TENANT_A", "TENANT_B"])
            self.assertEqual(len({row["order_id"] for row in rows}), 2)
            self.assertEqual({row["reason"]: row["count"] for row in audit_rows}.get("exact_fingerprint_match"), None)
            self.assertTrue(all(row["source_event_ids_json"] for row in rows))


if __name__ == "__main__":
    unittest.main()

