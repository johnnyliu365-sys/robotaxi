import unittest

from backend_order_decision import resolve_notification
from model_first_order_decision import resolve_notification_model_first


class OrderExtractionModelV2CasesTest(unittest.TestCase):
    def test_all_dispatched_marker_is_not_order(self):
        raw = "ZHEN :  🔼 以 上 全 派 出 🔼"
        result = resolve_notification_model_first(raw, "🈲MW主群派單🈲聊天收回訊息", "ZHEN")
        self.assertEqual(result["order_count"], 0)

    def test_inline_route_with_price_is_complete_order(self):
        raw = "uu : 龜山樂善三路62號到東區統領\n490"
        result = resolve_notification_model_first(raw, "「主」Ⓜ️MK×𝓚𝓚×𝙔𝙊𝙔𝙊", "uu")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "龜山樂善三路62號")
        self.assertEqual(order["dropoff"], "東區統領")
        self.assertEqual(order["remarks"], "490")
        self.assertTrue(order["can_auto_reply"])

    def test_short_poi_before_dropoff_arrow_is_complete_order(self):
        raw = "Hhh : 西門好樂迪 \n⬇️淡水"
        result = resolve_notification_model_first(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "Hhh")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "西門好樂迪")
        self.assertEqual(order["dropoff"], "淡水")
        self.assertTrue(order["can_auto_reply"])

    def test_backend_parser_also_handles_inline_route(self):
        raw = "uu : 龜山樂善三路62號到東區統領\n490"
        result = resolve_notification(raw, "「主」Ⓜ️MK×𝓚𝓚×𝙔𝙊𝙔𝙊", "uu")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "龜山樂善三路62號")
        self.assertEqual(order["dropoff"], "東區統領")

    def test_blank_line_separated_simple_orders_do_not_cross_merge(self):
        raw = "林森北413號\n⬇️新店\n\n五股區成泰路一段126號\n⬇️蘆洲三民"
        result = resolve_notification_model_first(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "")
        self.assertEqual(result["order_count"], 2)
        self.assertEqual(result["orders"][0]["pickup"], "林森北413號")
        self.assertEqual(result["orders"][0]["dropoff"], "新店")
        self.assertEqual(result["orders"][1]["pickup"], "五股區成泰路一段126號")
        self.assertEqual(result["orders"][1]["dropoff"], "蘆洲三民")

    def test_blank_line_integrated_orders_ignore_truncated_tail(self):
        raw = (
            "南京東路三段217號\n"
            "⬇️泰山\n\n"
            "士林福港街210巷17弄12號\n"
            "⬇️淡水\n\n"
            "五股區成泰路一段126"
        )
        result = resolve_notification_model_first(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "")
        self.assertEqual(result["order_count"], 2)
        self.assertEqual(result["orders"][0]["pickup"], "南京東路三段217號")
        self.assertEqual(result["orders"][0]["dropoff"], "泰山")
        self.assertEqual(result["orders"][1]["pickup"], "士林福港街210巷17弄12號")
        self.assertEqual(result["orders"][1]["dropoff"], "淡水")

    def test_car_says_is_not_split_into_pickup_dropoff(self):
        raw = (
            "MW市區單\n"
            "—————————\n"
            "Line名字：烏鴉\n"
            "時間：現在\n"
            "上車●台北市中山北路一段135巷32號\n"
            "目地：車上說\n"
            "日期：現在"
        )
        result = resolve_notification_model_first(raw, "🈲MW主群派單🈲聊天收回訊息", "")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "台北市中山北路一段135巷32號")
        self.assertEqual(order["dropoff"], "")


    def test_pickup_address_continuation_stays_pickup(self):
        raw = "0300\n上車\n深坑北深路\n3段111號\n下車\n延平北路6段155巷30號"
        result = resolve_notification_model_first(raw, "「補趟」 🌈天天 ✘ 🌊淡海 ✘ TR⚖️", "")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "深坑北深路3段111號")
        self.assertEqual(order["dropoff"], "延平北路6段155巷30號")
        self.assertEqual(order["order_time"], "03:00")

    def test_backend_pickup_address_continuation_stays_pickup(self):
        raw = "0300\n上車\n深坑北深路\n3段111號\n下車\n延平北路6段155巷30號"
        result = resolve_notification(raw, "「補趟」 🌈天天 ✘ 🌊淡海 ✘ TR⚖️", "")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "深坑北深路3段111號")
        self.assertEqual(order["dropoff"], "延平北路6段155巷30號")

    def test_multi_dropoff_route_words_are_cleaned(self):
        raw = (
            "+時間：7/4 3:00\n"
            "+上車：新莊中興街 41之1號\n"
            "+下車：先到文新路30號，再到林森北路85巷77號\n"
            "+人數：3\n"
            "+備註："
        )
        result = resolve_notification_model_first(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "新莊中興街 41之1號")
        self.assertEqual(order["dropoff"], "文新路30號 / 林森北路85巷77號")
        self.assertEqual(order["remarks"], "")
        self.assertEqual(order["order_time"], "03:00")

    def test_backend_multi_dropoff_route_words_are_cleaned(self):
        raw = (
            "+時間：7/4 3:00\n"
            "+上車：新莊中興街 41之1號\n"
            "+下車：先到文新路30號，再到林森北路85巷77號\n"
            "+人數：3\n"
            "+備註："
        )
        result = resolve_notification(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "")
        self.assertEqual(result["order_count"], 1)
        order = result["orders"][0]
        self.assertEqual(order["pickup"], "新莊中興街 41之1號")
        self.assertEqual(order["dropoff"], "文新路30號 / 林森北路85巷77號")
        self.assertEqual(order["remarks"], "")

    def test_integrated_bare_pickup_arrow_orders_do_not_cross_merge(self):
        raw = (
            "淡水長興街43巷12號\n"
            "⬇️台北\n\n"
            "北投區立賢路295號\n"
            "⬇️萬華區開封街二段75號\n"
            "3位，有盆栽需要立放\n\n"
            "17:00\n"
            "汐止區福德一路86巷34號\n"
            "⬇️忠孝東路四段170巷6弄12號\n"
            "✔️最短里程 使用乘車券"
        )
        result = resolve_notification_model_first(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "")
        self.assertEqual(result["order_count"], 3)
        self.assertEqual(result["orders"][0]["pickup"], "淡水長興街43巷12號")
        self.assertEqual(result["orders"][0]["dropoff"], "台北")
        self.assertEqual(result["orders"][1]["pickup"], "北投區立賢路295號")
        self.assertEqual(result["orders"][1]["dropoff"], "萬華區開封街二段75號")
        self.assertEqual(result["orders"][1]["remarks"], "3位，有盆栽需要立放")
        self.assertEqual(result["orders"][2]["order_time"], "17:00")
        self.assertEqual(result["orders"][2]["pickup"], "汐止區福德一路86巷34號")
        self.assertEqual(result["orders"][2]["dropoff"], "忠孝東路四段170巷6弄12號")
        self.assertEqual(result["orders"][2]["remarks"], "✔️最短里程 使用乘車券")

    def test_backend_integrated_bare_pickup_arrow_orders_do_not_cross_merge(self):
        raw = (
            "淡水長興街43巷12號\n"
            "⬇️台北\n\n"
            "北投區立賢路295號\n"
            "⬇️萬華區開封街二段75號\n"
            "3位，有盆栽需要立放\n\n"
            "17:00\n"
            "汐止區福德一路86巷34號\n"
            "⬇️忠孝東路四段170巷6弄12號\n"
            "✔️最短里程 使用乘車券"
        )
        result = resolve_notification(raw, "🌈E.D天天 & D.H淡海🌊 & TR🎡主群🈲️聊", "")
        self.assertEqual(result["order_count"], 3)
        self.assertEqual(result["orders"][0]["pickup"], "淡水長興街43巷12號")
        self.assertEqual(result["orders"][0]["dropoff"], "台北")
        self.assertEqual(result["orders"][1]["pickup"], "北投區立賢路295號")
        self.assertEqual(result["orders"][1]["dropoff"], "萬華區開封街二段75號")
        self.assertEqual(result["orders"][1]["remarks"], "3位，有盆栽需要立放")
        self.assertEqual(result["orders"][2]["order_time"], "17:00")
        self.assertEqual(result["orders"][2]["pickup"], "汐止區福德一路86巷34號")
        self.assertEqual(result["orders"][2]["dropoff"], "忠孝東路四段170巷6弄12號")
        self.assertEqual(result["orders"][2]["remarks"], "✔️最短里程 使用乘車券")


if __name__ == "__main__":
    unittest.main()
