package com.example.myapplication

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OrderParserTest {
    @Test
    fun normalizesIncompleteXinshengNorthRoadEtaTarget() {
        assertEquals(
            "台北市中山區新生北路一段108之3號",
            OrderRepository.normalizeEtaAddress("新生北路1段108-3")
        )
    }

    @Test
    fun removesAccidentalPickupPrefixBeforeAdministrativeAddressForEta() {
        assertEquals(
            "新北市淡水區北新路69巷40號",
            OrderRepository.normalizeEtaAddress("上新北市淡水區北新路69巷40號")
        )
    }

    @Test
    fun ignoresLateEtaSuccessFromPreviousOrder() {
        OrderRepository.clearActive()
        OrderRepository.beginEtaDecision("old-order", "15", readyImmediately = false)
        OrderRepository.beginEtaDecision("new-order", "10", readyImmediately = false)

        assertTrue(!OrderRepository.completeEtaSuccess("old-order", "5"))
        assertEquals(null, OrderRepository.etaTextForOrder("new-order"))
        OrderRepository.clearActive()
    }

    @Test
    fun etaTargetPrefersResolvedPickupCoordinates() {
        val order = CapturedOrder(
            id = "eta-coordinate-test",
            groupName = "【主】MG&MD 🈲聊",
            dispatcher = "Wei",
            fullContent = "上車地點：新生北路1段108-3",
            roadName = "新生北路1段108-3",
            timestamp = 1L,
            lat = 25.052685,
            lng = 121.520392
        )

        assertEquals("25.052685,121.520392", OrderRepository.buildEtaDestination(order))
    }

    @Test
    fun parsesCoordinatePickupWithPreviousAreaLabel() {
        val raw = """
            三芝
            導航🗺️25.24054648832747,121.46868246337003
            [D_TAG]三重
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("三芝 座標", result.pickup)
        assertEquals("三重", result.destination)
        assertEquals(25.24054648832747, result.pickupLat ?: 0.0, 0.0000001)
        assertEquals(121.46868246337003, result.pickupLng ?: 0.0, 0.0000001)
        assertEquals("25.24054648832747,121.46868246337003", result.pickupNavigationTarget)
        assertTrue(result.matchedRules.contains("pickup_coordinate"))
    }

    @Test
    fun parsesCoordinatePickupWithInlineAreaLabel() {
        val result = OrderParser.parseNotificationMessage(
            "三芝25.24054648832747,121.46868246337003[D_TAG]三重"
        ).single()

        assertTrue(result.isSuccess)
        assertEquals("三芝 座標", result.pickup)
        assertEquals("三重", result.destination)
        assertEquals("25.24054648832747,121.46868246337003", result.pickupNavigationTarget)
        assertTrue(result.matchedRules.contains("pickup_coordinate"))
    }

    @Test
    fun parsesExplicitPickupLabel() {
        val raw = """
            18:20
            上車地點：新北市三重中正南路226號
            (牛鍋涮牛肉門口)
            下車地點：台北中華錢櫃
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("新北市三重中正南路226號", result.pickup)
        assertEquals("台北中華錢櫃", result.destination)
        assertEquals("18:20", result.orderTime)
        assertTrue(result.matchedRules.contains("pickup_label"))
    }

    @Test
    fun parsesFlowIntent() {
        val result = OrderParser.parseNotificationMessage("龍華要去三重").single()

        assertTrue(result.isSuccess)
        assertEquals("龍華", result.pickup)
        assertEquals("三重", result.destination)
        assertTrue(result.matchedRules.contains("flow_a_to_b"))
    }

    @Test
    fun normalizesPickupSuffix() {
        val result = OrderParser.parseNotificationMessage("Ｍ中山晶華酒店#上車點").single()

        assertTrue(result.isSuccess)
        assertEquals("Ｍ中山晶華酒店", result.pickup)
    }

    @Test
    fun filtersNoiseLines() {
        val raw = """
            —————
            12:30
            新光三越A11#上車
            回10%
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("新光三越A11", result.pickup)
        assertEquals("12:30", result.orderTime)
        assertTrue(result.filteredLines.any { it.contains("回10%") })
    }

    @Test
    fun splitsIntegratedOrders() {
        val raw = """
            G 文山區木柵路一段
            下車地點：台北車站

            2000
            淡水捷運站
            ⬇️三芝馬偕
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw)

        assertEquals(2, results.size)
        assertEquals("文山區木柵路一段", results[0].pickup)
        assertEquals("淡水捷運站", results[1].pickup)
    }

    @Test
    fun doesNotStealDestinationFromNextIntegratedOrder() {
        val raw = """
            1840 忠孝東路六段225巷四弄
            八德長興二路16號
            ⬇️：中壢
            中山區新生北路二段62巷5號
            到新莊
            100/20
            中山區北安路269號（停忠烈祠旁空地）
            100/20
            19:00板橋區三民路一段一巷49號
            ⬇️中和區
            無菸車
            1840 淡水區中正東路二段69號
            ⬇️：新北市三芝區
            2000 內湖區成功路四段61巷39號
            •——𝙆 𝙆•𝙈𝙆•𝙔𝙊𝙔𝙊整合單——•
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw)
        val summary = results.joinToString("\n") { "${it.pickup} -> ${it.destination} [${it.failureReason}]" }
        assertTrue(summary, results.any { it.pickup == "忠孝東路六段225巷四弄" })
        assertTrue(summary, results.any { it.pickup == "八德長興二路16號" })
        assertTrue(summary, results.any { it.pickup == "中山區新生北路二段62巷5號" })
        assertTrue(summary, results.any { it.pickup == "板橋區三民路一段一巷49號" })
        val first = results.first { it.pickup == "忠孝東路六段225巷四弄" }
        val bade = results.first { it.pickup == "八德長興二路16號" }
        val xinsheng = results.first { it.pickup == "中山區新生北路二段62巷5號" }
        val banqiao = results.first { it.pickup == "板橋區三民路一段一巷49號" }

        assertEquals("", first.destination)
        assertEquals("中壢", bade.destination)
        assertEquals("新莊", xinsheng.destination)
        assertEquals("中和區", banqiao.destination)
        assertTrue(results.none { it.pickup == "忠孝東路六段225巷四弄" && it.destination == "中壢" })
    }

    @Test
    fun splitsDenseIntegratedOrderWithCampusDormRemark() {
        val raw = """
            板橋大仁街52
            [D_TAG]中山
            文山區指南路二段64號
            （校門口開進來上山到宿舍）
            [D_TAG]大安
            2120
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw)
        val summary = results.joinToString("\n") {
            "${it.pickup} -> ${it.destination} @ ${it.orderTime} / ${it.remarks} [${it.failureReason}]"
        }

        assertEquals(summary, 2, results.size)
        assertEquals(summary, "板橋大仁街52", results[0].pickup)
        assertEquals(summary, "中山", results[0].destination)
        assertEquals(summary, "文山區指南路二段64號", results[1].pickup)
        assertEquals(summary, "大安", results[1].destination)
        assertEquals(summary, "2120", results[1].orderTime)
        assertTrue(results[1].remarks.contains("校門口開進來上山到宿舍"))
    }

    @Test
    fun parsesReservationListByLandmarkPriority() {
        val raw = """
            🐎馬偕預約：
            到皆標🍄🍄BBBBB
            21:00
            淡水捷運
            ⬇️三芝馬偕新棟
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("淡水捷運", result.pickup)
        assertEquals("三芝馬偕新棟", result.destination)
        assertEquals("21:00", result.orderTime)
    }

    @Test
    fun parsesInlinePickupAndDestinationSuffixes() {
        val raw = """
            蘆洲復興路244號上車
            中山區中原街59號下車
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("蘆洲復興路244號", result.pickup)
        assertEquals("中山區中原街59號", result.destination)
    }

    @Test
    fun keepsGenericDistrictDestinationForFareEstimate() {
        val result = OrderParser.parseNotificationMessage("G 三重江月\n⬇️板橋").single()

        assertTrue(result.isSuccess)
        assertEquals("三重江月", result.pickup)
        assertEquals("板橋", result.destination)
    }

    @Test
    fun doesNotSucceedOnIncompleteHeaderOnlyOrder() {
        val raw = """
            MW市區單
            —————————
            時間：現在
            上車
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertEquals(C_P0, result.failureReason)
        assertEquals("地址解析中...", result.pickup)
        assertEquals(EvidenceConfidence.NONE, result.pickupConfidence)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R1))
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R9))
    }

    @Test
    fun parsesMwCompleteOrderWithBulletLabel() {
        val raw = """
            MW市區單
            —————————
            時間：現在
            上車●
            環河北路二段269號
            [D_TAG]:北深路三段197號
            日期：5/7
            備註：
            —————————
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertTrue(result.isSuccess)
        assertEquals("環河北路二段269號", result.pickup)
        assertEquals("北深路三段197號", result.destination)
    }

    @Test
    fun parsesMwOfficialOrderWithLineNameAndSameLineBulletPickup() {
        val raw = """
            MW市區單
            —————————
            Line名字：賀小姐
            時間：現在
            上車●板橋文化路二段385之7號
            目地：延平北路三段83巷13弄10號
            日期：
            備註：
            —————————
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertTrue(result.isSuccess)
        assertEquals("板橋文化路二段385之7號", result.pickup)
        assertEquals("延平北路三段83巷13弄10號", result.destination)
        assertTrue(result.filteredLines.any { it.contains("Line名字") })
    }

    @Test
    fun parsesMwOfficialOrderWithDecoratedLineName() {
        val raw = """
            MW市區單
            —————————
            Line名字：💕🌸🐯汶淩🐯🌸💕
            時間：現在
            上車●中山北路一段83巷9號-1
            目地：泰山區工專路82巷5號
            日期：今天
            備註：
            —————————
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertTrue(result.isSuccess)
        assertEquals("中山北路一段83巷9號-1", result.pickup)
        assertEquals("泰山區工專路82巷5號", result.destination)
        assertTrue(result.filteredLines.any { it.contains("Line名字") })
    }

    @Test
    fun doesNotSucceedOnMwHeaderWithOnlyTime() {
        val raw = """
            MW市區單
            —————————
            時間：19:30
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertEquals(C_P0, result.failureReason)
        assertEquals("地址解析中...", result.pickup)
    }

    @Test
    fun ignoresMwDriverTaggedReport() {
        val raw = """
            @派單MW市區單
            -------------------------
            上車:環河北路二段269號
            目地:北深路三段197號
            時間:
            日期:
            ----------------------
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單")

        assertTrue(results.isEmpty())
    }

    @Test
    fun ignoresDispatcherMentionArrowDriverReport() {
        val raw = """
            @派單
            ⬆️中山北路一段83巷9號-1
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單")

        assertTrue(results.isEmpty())
    }

    @Test
    fun ignoresDriverCarCardMessage() {
        val raw = """
            駕駛：王先生
            車型：Toyota Altis
            車色：白
            車號：ABC-1234
            禁菸
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw)

        assertTrue(OrderParser.isCarCard(raw))
        assertTrue(results.isEmpty())
    }

    @Test
    fun ignoresDriverNumberCardTemplate() {
        val raw = """
            胖達Panda :   Ⓜ️ . ღ . Ⓜ️
            ••••••••••••••••••••
            編號：048
            名字
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw)

        assertTrue(OrderParser.isCarCard(raw))
        assertTrue(results.isEmpty())
    }

    @Test
    fun ignoresMwSharedRideCarCardBeforeDispatcherWhitelist() {
        val raw = "MW 駕駛：A195 ===共乘資訊=== 車型： Elantra 車色： 白 車號： 8128 名"

        val results = OrderParser.parseNotificationMessage(raw)

        assertTrue(OrderParser.isCarCard(raw))
        assertTrue(results.isEmpty())
    }

    @Test
    fun ignoresInlineDriverNumberCardTemplate() {
        val raw = "YueT :   Ⓜ️ 𝙈.𝙆 ღ 𝙆.𝙆 Ⓜ️ •••••••••••••••••••• 編號：243"

        val results = OrderParser.parseNotificationMessage(raw)

        assertTrue(OrderParser.isCarCard(raw))
        assertTrue(results.isEmpty())
    }

    @Test
    fun keepsOfficialArrowDestinationOrder() {
        val raw = """
            G 三重江月
            ⬇️板橋
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("三重江月", result.pickup)
        assertEquals("板橋", result.destination)
    }

    @Test
    fun parsesBareArrowPickupAndDestination() {
        val raw = """
            ⬆文山區指南路二段64號
            ⬇大安
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("文山區指南路二段64號", result.pickup)
        assertEquals("大安", result.destination)
    }

    @Test
    fun keepsPickupWhenParkingInstructionContainsSecondPickupTag() {
        val raw = """
            ⏰14:10
            [P_TAG]淡水區學府路136巷55號（請司機停[P_TAG]處巷內711
            [D_TAG]林森北路289號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("淡水區學府路136巷55號", result.pickup)
        assertEquals("林森北路289號", result.destination)
    }

    @Test
    fun parsesFleetCodeLandmarkWithGenericDistrictDestination() {
        val result = OrderParser.parseNotificationMessage("K 吉星港式飲茶\n[D_TAG]萬華").single()

        assertTrue(result.isSuccess)
        assertEquals("吉星港式飲茶", result.pickup)
        assertEquals("萬華", result.destination)
    }

    @Test
    fun parsesSchoolLandmarkPickupWithTaggedDestination() {
        val raw = """
            實踐大學
            [D_TAG]淡水區北新里北新路184巷57號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("實踐大學", result.pickup)
        assertEquals("淡水區北新里北新路184巷57號", result.destination)
    }

    @Test
    fun parsesKtvPickupToCommunityDestination() {
        val result = OrderParser.parseNotificationMessage("好樂迪錦州店到仙境傳說社區").single()

        assertTrue(result.isSuccess)
        assertEquals("好樂迪錦州店", result.pickup)
        assertEquals("仙境傳說社區", result.destination)
    }

    @Test
    fun parsesStreetStorePoiPickupWithIntegratedTail() {
        val raw = """
            錦州街麥當勞
            ⬇️三重
            •——𝙈𝙆•𝙔𝙊𝙔𝙊整合單——•
                Ⓜ️⁵⁰/₂₀直𝟰ᴋᴍ內𝟭𝟯𝟬Ⓜ️
            ♡客上：無指定請導航最短
            ♡客下：回金主動私訊唷🥰
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("錦州街麥當勞", result.pickup)
        assertEquals("三重", result.destination)
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R1))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R2))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R9))
    }

    @Test
    fun keepsShortRawFlowPickupAsGridEvidenceWithoutCoordinateParsing() {
        val raw = """
            陶雞到萬華
            帶上樓900匯款
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("陶雞", result.pickup)
        assertEquals("萬華", result.destination)
        assertEquals("帶上樓900", result.remarks)
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R1))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R2))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R9))
        assertTrue(result.matchedRules.contains("raw_flow_pickup_to_destination"))
    }

    @Test
    fun parsesMwVenuePickupWithGenericDistrictDestination() {
        val raw = """
            MW市區單
            —————————
            [P_TAG]●大直典華
            [D_TAG]：蘆洲
            日期：05/09
            —
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertTrue(result.isSuccess)
        assertEquals("大直典華", result.pickup)
        assertEquals("蘆洲", result.destination)
    }

    @Test
    fun parsesCompleteLabeledOrderWithCityDropoffWithoutTruncationRisk() {
        val raw = """
            •———𝙈.𝙆•叫車單———•
            時間：現在
            上車：台北市忠孝東路四段205巷39號

            下車：桃園
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("台北市忠孝東路四段205巷39號", result.pickup)
        assertEquals("桃園", result.destination)
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R7))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R9))
    }

    @Test
    fun doesNotSucceedWhenOnlyDestinationExists() {
        val result = OrderParser.parseNotificationMessage("下車：台北市中山區民生東路一段77號").single()

        assertEquals(C_P0, result.failureReason)
        assertEquals("地址解析中...", result.pickup)
        assertEquals("台北市中山區民生東路一段77號", result.destination)
    }

    @Test
    fun parsesConversationalRideRequest() {
        val result = OrderParser.parseNotificationMessage("我要叫車， 現在在淡水馬偕舊 大樓， 要回淡水大仁街3號").single()

        assertTrue(result.isSuccess)
        assertEquals("淡水馬偕舊 大樓", result.pickup)
        assertEquals("淡水大仁街3號", result.destination)
    }

    @Test
    fun parsesPickupOnlyRideRequestLabel() {
        val result = OrderParser.parseNotificationMessage("叫車：110臺北市信義區興雅里松高路11號").single()

        assertTrue(result.isSuccess)
        assertEquals("110臺北市信義區興雅里松高路11號", result.pickup)
        assertEquals("", result.destination)
    }

    @Test
    fun parsesPickupLineWithRideToDestinationCue() {
        val raw = """
            三芝國中門口公車站
            搭到淡水真理大學
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("三芝國中門口公車站", result.pickup)
        assertEquals("淡水真理大學", result.destination)
    }

    @Test
    fun keepsBlankLineDestinationCueWithPreviousPickup() {
        val raw = """
            板橋區華江一路119號

            到：新店區北新路一段165號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("板橋區華江一路119號", result.pickup)
        assertEquals("新店區北新路一段165號", result.destination)
    }

    @Test
    fun keepsBlankLineTaggedDestinationWithPreviousPickup() {
        val raw = """
            📍—乘車單—📍
            ┅┅┅┅┅┅┅┅┅┅┅
            日期：5/9
            時間：17:10
            上車：新北市樹林區八德街280巷3號

            下車：110臺北市信義區興雅里忠孝東路五段19之1號

            -----------------1319🔖
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("新北市樹林區八德街280巷3號", result.pickup)
        assertEquals("110臺北市信義區興雅里忠孝東路五段19之1號", result.destination)
    }

    @Test
    fun parsesRideRequestLabelWithInlineFlow() {
        val result = OrderParser.parseNotificationMessage("叫車：桃園區中正路1370號 到蘆洲民權路134號").single()

        assertTrue(result.isSuccess)
        assertEquals("桃園區中正路1370號", result.pickup)
        assertEquals("蘆洲民權路134號", result.destination)
    }

    @Test
    fun keepsColonPickupWithBlankLineTaggedDestination() {
        val raw = """
            ：淡水區中山北路二段165號

            下車：淡水區中山北路二段185號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("淡水區中山北路二段165號", result.pickup)
        assertEquals("淡水區中山北路二段185號", result.destination)
    }

    @Test
    fun keepsYoyoCityOrderWithBlankLineBetweenPickupAndDestination() {
        val raw = """
            【  👼🏻 𝒀𝒐𝒀𝒐悠遊市區叫車  】

            時間：19:00
            上車：台北市內湖區新明路321巷10弄20號

            下車：105臺北市松山區健康路325巷7號
            人數：1
            備註：
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("台北市內湖區新明路321巷10弄20號", result.pickup)
        assertEquals("105臺北市松山區健康路325巷7號", result.destination)
    }

    @Test
    fun stripsMgMdDecorationTail() {
        val raw = """
            1830
            五股成泰路一段8巷6號
            中山區
            ⎯⎯⎯⎯ 𝓜𝓖 & 𝓜𝓓⎯⎯⎯⎯
            ♡𝟱𝟬/𝟮𝟬無𝟮𝗸𝗺𝟭𝟬𝟬
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("五股成泰路一段8巷6號", result.pickup)
        assertEquals("中山區", result.destination)
        assertEquals("1830", result.orderTime)
    }

    @Test
    fun parsesInlineDestinationTagOnSameLine() {
        val result = OrderParser.parseNotificationMessage("松江南京6號出口[D_TAG]淡水").single()

        assertTrue(result.isSuccess)
        assertEquals("松江南京6號出口", result.pickup)
        assertEquals("淡水", result.destination)
    }

    @Test
    fun parsesInlineDestinationTagWithLabelText() {
        val raw = """
            新莊區新北大道四段63號
            [D_TAG]下車：忠孝東路四段341號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("新莊區新北大道四段63號", result.pickup)
        assertEquals("忠孝東路四段341號", result.destination)
    }

    @Test
    fun parsesStandaloneTagLines() {
        val raw = """
            [P_TAG]
            林森北路131號
            [D_TAG]
            臥龍街268號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("林森北路131號", result.pickup)
        assertEquals("臥龍街268號", result.destination)
    }

    @Test
    fun parsesTaggedReservationWithFullWidthColon() {
        val raw = """
            時間：稍後7:00上車
            [P_TAG]：新店區安忠路57巷3號
            [D_TAG]：松山區南京東路五段61號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("新店區安忠路57巷3號", result.pickup)
        assertEquals("松山區南京東路五段61號", result.destination)
    }

    @Test
    fun parsesFleetCodeWithTaggedDestinationAndRemark() {
        val raw = """
            G 林森北首席
            [D_TAG]桃園
            要有舊哀鳳線
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("林森北首席", result.pickup)
        assertEquals("桃園", result.destination)
        assertTrue(result.remarks.contains("要有舊哀鳳線"))
    }

    @Test
    fun ignoresStickerNotifications() {
        val results = OrderParser.parseNotificationMessage("D 傳送了貼圖")

        assertTrue(results.isEmpty())
    }

    @Test
    fun parsesFleetCodeTimeInlineDestinationWithRemark() {
        val result = OrderParser.parseNotificationMessage("X 1830松山機場[D_TAG]永和 休旅+100").single()

        assertTrue(result.isSuccess)
        assertEquals("松山機場", result.pickup)
        assertEquals("永和", result.destination)
        assertTrue(result.remarks.contains("休旅+100"))
        assertEquals("1830", result.orderTime)
    }

    @Test
    fun parsesFleetCodeInlineDestinationWithoutTime() {
        val result = OrderParser.parseNotificationMessage("S 蘆洲區中興街89號[D_TAG]新莊後港一路").single()

        assertTrue(result.isSuccess)
        assertEquals("蘆洲區中興街89號", result.pickup)
        assertEquals("新莊後港一路", result.destination)
    }

    @Test
    fun parsesPickupSuffixWithNextLineDestination() {
        val raw = """
            土城延吉街365號上車
            民權東路三段60巷13弄42號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("土城延吉街365號", result.pickup)
        assertEquals("民權東路三段60巷13弄42號", result.destination)
    }

    @Test
    fun parsesReservationLabelsWithAddressOnNextLine() {
        val raw = """
            您好  ~
            我要預約今天：1800
            上車：
            新莊區中和街31巷20號
            下車：
            桃園市桃園區青溪里
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("新莊區中和街31巷20號", result.pickup)
        assertEquals("桃園市桃園區青溪里", result.destination)
        assertEquals("1800", result.orderTime)
    }

    @Test
    fun doesNotTreatPaymentBeforeDropoffAsDestination() {
        val raw = """
            上車地址：承德路一段51號
            下車前轉帳
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("承德路一段51號", result.pickup)
        assertEquals("", result.destination)
        assertTrue(result.remarks.contains("下車前轉帳"))
    }

    @Test
    fun keepsDestinationWhenPaymentBeforeDropoffIsRemark() {
        val raw = """
            上車地址：承德路一段51號
            下車地址：新莊後港一路
            下車前轉帳
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("承德路一段51號", result.pickup)
        assertEquals("新莊後港一路", result.destination)
        assertTrue(result.remarks.contains("下車前轉帳"))
    }

    @Test
    fun parsesPickupWithConnectToDestinationPhrase() {
        val raw = """
            現在
            108臺北市萬華區青山里西園路一段168號上車
            接到三重區自強路一段160巷1弄1號
            需要帶進
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("108臺北市萬華區青山里西園路一段168號", result.pickup)
        assertEquals("三重區自強路一段160巷1弄1號", result.destination)
        assertTrue(result.remarks.contains("需要帶進"))
    }

    @Test
    fun parsesParkLandmarkPickupWithNumberedDestination() {
        val raw = """
            ————————————
            時間：現在
            上車：花博公園圓山3
            下車：
            1。北新路182巷39號2號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("花博公園圓山3", result.pickup)
        assertEquals("北新路182巷39號2號", result.destination)
    }

    @Test
    fun parsesSpeakerPrefixedTemplePickupWithArrowDestination() {
        val result = OrderParser.parseNotificationMessage("小噯 : 賢孝玄聖殿⬇️淡水老王炸烤").single()

        assertTrue(result.isSuccess)
        assertEquals("賢孝玄聖殿", result.pickup)
        assertEquals("淡水老王炸烤", result.destination)
    }

    @Test
    fun parsesSpeakerPrefixedRestaurantPickupWithArrowDistrictDestination() {
        val result = OrderParser.parseNotificationMessage("彤彤 : 熊霸羊肉爐⬇️淡水").single()

        assertTrue(result.isSuccess)
        assertEquals("熊霸羊肉爐", result.pickup)
        assertEquals("淡水", result.destination)
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R1))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R7))
        assertFalse(result.riskFlags.contains(OrderRiskFlag.R9))
    }

    @Test
    fun parsesSenderLineBeforeHospitalPickup() {
        val raw = """
            Wei : 22:00
            汐止國泰醫院
            ⬇️中正區延平南路107號
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("汐止國泰醫院", result.pickup)
        assertEquals("中正區延平南路107號", result.destination)
        assertEquals("22:00", result.orderTime)
    }

    @Test
    fun keepsMwVenueOrderBeforeDriverReplyTail() {
        val raw = """
            MW市區單
            —————————
            時間：現在
            [P_TAG]● 1001 Nights Taipei 一千零一夜 (水煙館)
            [D_TAG]：淡江大學男宿（校外宿）
            日期：5/9
            備註：小心在路上
            ————————— @ᴢʜᴇɴ 到謝謝（市南京東路五段8號）
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertTrue(result.isSuccess)
        assertEquals("1001 Nights Taipei 一千零一夜 (水煙館)", result.pickup)
        assertEquals("淡江大學男宿（校外宿）", result.destination)
    }

    @Test
    fun parsesReservationWithEveningTextTime() {
        val raw = """
            預約 晚上8點20分
            三芝智成街23號上車
            三重下車
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("三芝智成街23號", result.pickup)
        assertEquals("三重", result.destination)
    }

    @Test
    fun ignoresPureMgMdDecoration() {
        val results = OrderParser.parseNotificationMessage("𝓜𝓖 & 𝓜𝓓")

        assertTrue(results.isEmpty())
    }

    @Test
    fun parsesConversationalFromToRideRequestWithAsapRemark() {
        val result = OrderParser.parseNotificationMessage("我叫車 。從台北市中山北路二段131號到暖暖街530巷84弄 ASAP").single()

        assertTrue(result.isSuccess)
        assertEquals("台北市中山北路二段131號", result.pickup)
        assertEquals("暖暖街530巷84弄", result.destination)
        assertTrue(result.remarks.contains("ASAP"))
        assertTrue(result.matchedRules.contains("flow_a_to_b"))
    }

    @Test
    fun parsesXizhiLandmarkFlowToAddress() {
        val raw = """
            uu : 0120
            汐止芬多精到三重大仁街49
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("汐止芬多精", result.pickup)
        assertEquals("三重大仁街49", result.destination)
        assertEquals("0120", result.orderTime)
    }

    @Test
    fun parsesSchoolLandmarkBeforeArrowDestination() {
        val raw = """
            uu : 能仁家商
            ⬇️永和
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertTrue(result.isSuccess)
        assertEquals("能仁家商", result.pickup)
        assertEquals("永和", result.destination)
    }

    @Test
    fun ignoresCarCardWithPleaseBoardOnTimeReminder() {
        val raw = """
            MW 駕駛：A848
            ===共乘資訊===
            車型： RAV4休旅
            車色： 鐵灰
            車號：9676
            名字：Sam.C
            電話：0979588770
            ---------------------
            🚫禁煙、檳榔、飲食
            ⚠️請準時上車
        """.trimIndent()

        val results = OrderParser.parseNotificationMessage(raw)

        assertTrue(OrderParser.isCarCard(raw))
        assertTrue(results.isEmpty())
    }

    @Test
    fun ignoresBareBoardingReminderWithoutLocationEvidence() {
        val results = OrderParser.parseNotificationMessage("請準時上車")

        assertTrue(results.isEmpty())
    }

    @Test
    fun keepsCandidateWhenDirectiveAndAddressEvidenceAreBothPresent() {
        val result = OrderParser.parseNotificationMessage("我要叫車，從台北市中山北路二段131號到暖暖街530巷84弄").single()

        assertTrue(result.isSuccess)
        assertEquals("台北市中山北路二段131號", result.pickup)
        assertEquals("暖暖街530巷84弄", result.destination)
    }

    @Test
    fun normalizesTaoyuanAirportTerminalAliasesAsStrongPickupEvidence() {
        val result = OrderParser.parseNotificationMessage(
            """
            阿夢 : 桃T1
            [D_TAG] : 萬華區
            帶上樓
            900匯款
            """.trimIndent()
        ).single()

        assertTrue(result.isSuccess)
        assertEquals("桃園機場第一航廈", result.pickup)
        assertEquals("萬華區", result.destination)
    }

    @Test
    fun normalizesStandaloneAirportTerminalTypoAliases() {
        val firstTerminal = OrderParser.parseNotificationMessage("一行[D_TAG]萬華").single()
        val secondTerminal = OrderParser.parseNotificationMessage("桃機T2[D_TAG]板橋").single()

        assertTrue(firstTerminal.isSuccess)
        assertEquals("桃園機場第一航廈", firstTerminal.pickup)
        assertEquals("萬華", firstTerminal.destination)
        assertTrue(secondTerminal.isSuccess)
        assertEquals("桃園機場第二航廈", secondTerminal.pickup)
        assertEquals("板橋", secondTerminal.destination)
    }

    @Test
    fun handlesAirportPickupAndDropoffWordsAsGeneralAirportCues() {
        val airportPickup = OrderParser.parseNotificationMessage("接機 桃T1[D_TAG]萬華").single()
        val airportDropoff = OrderParser.parseNotificationMessage("送機 板橋[D_TAG]桃機T2").single()

        assertTrue(airportPickup.isSuccess)
        assertEquals("桃園機場第一航廈", airportPickup.pickup)
        assertEquals("萬華", airportPickup.destination)
        assertTrue(airportDropoff.isSuccess)
        assertEquals("板橋", airportDropoff.pickup)
        assertEquals("桃園機場第二航廈", airportDropoff.destination)
    }

    @Test
    fun ignoresAnyMentionedDriverOrDispatcherMessageEvenWithOrderShape() {
        val dispatcherMention = OrderParser.parseNotificationMessage(
            """
            @派單
            [P_TAG]桃T1
            [D_TAG]萬華
            """.trimIndent()
        )
        val driverMention = OrderParser.parseNotificationMessage("@小陳 桃T1[D_TAG]萬華")

        assertTrue(dispatcherMention.isEmpty())
        assertTrue(driverMention.isEmpty())
    }

    @Test
    fun doesNotSucceedOnMalformedFleetCodeOnly() {
        val result = OrderParser.parseNotificationMessage("G 12:1").single()

        assertEquals(C_P0, result.failureReason)
        assertEquals("地址解析中...", result.pickup)
    }

    @Test
    fun acceptsCommunityPickupAndLabeledLandmarkDestination() {
        val result = OrderParser.parseNotificationMessage("蒔 : [P_TAG]：宏國青山 [D_TAG]：BDG 酒吧").single()

        assertNull(result.failureReason)
        assertEquals("宏國青山", result.pickup)
        assertEquals("BDG 酒吧", result.destination)
        assertTrue(result.matchedRules.contains("pickup_label"))
        assertTrue(result.matchedRules.contains("destination_label"))
    }

    @Test
    fun acceptsNightclubPickupWithGenericDistrictDestination() {
        val result = OrderParser.parseNotificationMessage("Wei : wave 夜店 [D_TAG]新莊").single()

        assertNull(result.failureReason)
        assertEquals("wave 夜店", result.pickup)
        assertEquals("新莊", result.destination)
        assertTrue(result.matchedRules.contains("inline_pickup_before_destination_tag"))
    }

    @Test
    fun keepsKnownPickupEvenWhenDestinationIsMissing() {
        val result = OrderParser.parseNotificationMessage(
            """
            MW市區單
            時間：23:30
            [P_TAG]●陽明山屋頂上
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("陽明山屋頂上", result.pickup)
        assertEquals("", result.destination)
    }

    @Test
    fun parsesReservationWithPausePointAsRemark() {
        val raw = """
            預約時間: 5/17 02:50
            上車點: 104臺北市中山區長安東路二段178號 178-1號1樓
            暫停點: 濱海路一段306巷9弄61號
            下車點: 淡水真理巷口蒸餃（新民街180巷口）
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("104臺北市中山區長安東路二段178號 178-1號1樓", result.pickup)
        assertEquals("淡水真理巷口蒸餃（新民街180巷口）", result.destination)
        assertEquals("5/17 02:50", result.orderTime)
        assertTrue(result.remarks.contains("暫停點 濱海路一段306巷9弄61號"))
    }

    @Test
    fun keepsMwMidStopInRemarksWithoutIntegratedSplitRisk() {
        val raw = """
            MW市區單
            —————————
            Line名字：吏銓
            時間：現在
            上車●新莊區中原路323號
            （大馬路旁
            中途：板橋民生路三段325號
            目地：信義區松壽路20號
            日期：
            備註：
            —————————
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw, groupName = "MW主群派單").single()

        assertNull(result.failureReason)
        assertEquals("新莊區中原路323號", result.pickup)
        assertEquals("信義區松壽路20號", result.destination)
        val debug = "remarks=${result.remarks}; risks=${result.riskFlags}; matched=${result.matchedRules}"
        assertTrue(debug, result.remarks.contains("中途"))
        assertTrue(debug, result.remarks.contains("板橋民生路三段325號"))
        assertTrue(debug, !result.riskFlags.contains(OrderRiskFlag.R8))
        assertTrue(debug, !result.riskFlags.contains(OrderRiskFlag.R9))
    }

    @Test
    fun parsesSpeakerPickupWithStandaloneToDestinationLine() {
        val raw = """
            真 : 米蘭山莊
            到
            新春街85巷（首鼎）
        """.trimIndent()

        val result = OrderParser.parseNotificationMessage(raw).single()

        assertNull(result.failureReason)
        assertEquals("米蘭山莊", result.pickup)
        assertEquals("新春街85巷（首鼎）", result.destination)
        assertTrue(result.matchedRules.contains("destination_cue_next_line"))
    }

    @Test
    fun parsesSelfLocationRideRequestFlow() {
        val result = OrderParser.parseNotificationMessage(
            "我人在淡金路三段195號 叫一部車帶我去尊爵 KTV .淡水北投子1之15號"
        ).single()

        assertNull(result.failureReason)
        assertEquals("淡金路三段195號", result.pickup)
        assertEquals("尊爵 KTV .淡水北投子1之15號", result.destination)
        assertTrue(result.matchedRules.contains("self_at_flow"))
    }

    @Test
    fun parsesSpeakerSelfLocationToFlow() {
        val result = OrderParser.parseNotificationMessage(
            "PEI : 我在萬華峨嵋街115號，去三峽區大同路188號"
        ).single()

        assertNull(result.failureReason)
        assertEquals("萬華峨嵋街115號", result.pickup)
        assertEquals("三峽區大同路188號", result.destination)
    }

    @Test
    fun parsesTypoSelfLocationWithNextLineDestinationCue() {
        val result = OrderParser.parseNotificationMessage(
            """
            皮皮發 : 我我在新店區中正路700巷
            要到國父紀念館3號
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("新店區中正路700巷", result.pickup)
        assertEquals("國父紀念館3號", result.destination)
    }

    @Test
    fun acceptsRecentLandmarkPickupAliases() {
        val school = OrderParser.parseNotificationMessage("Ｍ醒吾科大(地球儀右邊)\n[D_TAG]中和").single()
        val postOffice = OrderParser.parseNotificationMessage("MW市區單\n時間：現在\n[P_TAG]●八里龍形郵局\n[D_TAG]：").single()
        val club = OrderParser.parseNotificationMessage("MW市區單\n[P_TAG]●dd night club\n[D_TAG]：輔大文藝門/514巷").single()
        val rink = OrderParser.parseNotificationMessage("詩詩 : k迎風溜冰場\n[D_TAG]：大直捷運站").single()
        val attUniqlo = OrderParser.parseNotificationMessage("詩詩 : ：ATT UNIQLO\n[D_TAG]：茹曦酒店").single()
        val breeze101 = OrderParser.parseNotificationMessage("M 微風南山對面的101大門\n[D_TAG]中和\n📌禁菸車").single()
        val fleet101 = OrderParser.parseNotificationMessage("M 101\n[D_TAG]中和\n📌禁菸車").single()
        val tagged101 = OrderParser.parseNotificationMessage("[P_TAG]: 101\n[D_TAG]:\n中和區興南路一段85巷37號").single()

        assertNull(school.failureReason)
        assertEquals("醒吾科大(地球儀右邊)", school.pickup)
        assertEquals("中和", school.destination)
        assertNull(postOffice.failureReason)
        assertEquals("八里龍形郵局", postOffice.pickup)
        assertNull(club.failureReason)
        assertEquals("dd night club", club.pickup)
        assertEquals("輔大文藝門/514巷", club.destination)
        assertNull(rink.failureReason)
        assertEquals("迎風溜冰場", rink.pickup)
        assertEquals("大直捷運站", rink.destination)
        assertNull(attUniqlo.failureReason)
        assertEquals("ATT UNIQLO", attUniqlo.pickup)
        assertEquals("茹曦酒店", attUniqlo.destination)
        assertNull(breeze101.failureReason)
        assertEquals("微風南山對面的101大門", breeze101.pickup)
        assertEquals("中和", breeze101.destination)
        assertTrue(breeze101.remarks.contains("禁菸車"))
        assertNull(fleet101.failureReason)
        assertEquals("101", fleet101.pickup)
        assertEquals("中和", fleet101.destination)
        assertNull(tagged101.failureReason)
        assertEquals("101", tagged101.pickup)
        assertEquals("中和區興南路一段85巷37號", tagged101.destination)
    }

    @Test
    fun parsesStandaloneRideToVerbAliases() {
        val result = OrderParser.parseNotificationMessage("三芝國中門口公車站\n搭到淡水真理大學").single()

        assertNull(result.failureReason)
        assertEquals("三芝國中門口公車站", result.pickup)
        assertEquals("淡水真理大學", result.destination)
    }

    @Test
    fun acceptsPediatricClinicPickupWithSendToDestination() {
        val result = OrderParser.parseNotificationMessage(
            """
            三芝彭小兒科
            今天 20：05
            送到馬偕護專三芝校區（舊棟）宿舍門口
            2人
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("三芝彭小兒科", result.pickup)
        assertEquals("馬偕護專三芝校區（舊棟）宿舍門口", result.destination)
        assertEquals("20：05", result.orderTime)
    }

    @Test
    fun stripsFleetMPrefixBeforeExplicitAddress() {
        val result = OrderParser.parseNotificationMessage("Ｍ新莊區新莊路550號\n[D_TAG]板橋").single()

        assertNull(result.failureReason)
        assertEquals("新莊區新莊路550號", result.pickup)
        assertEquals("板橋", result.destination)
    }

    @Test
    fun acceptsTaipeiDomeAsPickupLandmark() {
        val result = OrderParser.parseNotificationMessage("台北大巨蛋\n[D_TAG]新莊").single()

        assertNull(result.failureReason)
        assertEquals("台北大巨蛋", result.pickup)
        assertEquals("新莊", result.destination)
    }

    @Test
    fun acceptsMiramarPickupWithoutFallingBackToDropoffAddress() {
        val result = OrderParser.parseNotificationMessage(
            """
            🚕TR優質共乘🚕
            [P_TAG]：大直美麗華
            [D_TAG]：沙崙路333號
            ⏰時間：現任
            👩🏻‍🤝‍👨🏼人數：1
            ⚠️備註：乾淨
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("大直美麗華", result.pickup)
        assertEquals("沙崙路333號", result.destination)
    }

    @Test
    fun mergesManualReportAddressContinuationAfterRoadSegment() {
        val result = OrderParser.parseNotificationMessage(
            """
            蒔 : 板橋南雅南路二段
            144巷18號
            ▪️費率200/20
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("板橋南雅南路二段144巷18號", result.pickup)
        assertEquals("", result.destination)
    }

    @Test
    fun acceptsWhiteSandBayPickupWithDestinationTag() {
        val result = OrderParser.parseNotificationMessage(
            """
            詩詩 : 白沙灣
            [D_TAG]：老地方 在去 三芝馬偕護專 舊棟
            備註：
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("白沙灣", result.pickup)
        assertEquals("老地方 在去 三芝馬偕護專 舊棟", result.destination)
    }

    @Test
    fun acceptsVeteransGeneralBuildingPickupWithPlusLabels() {
        val result = OrderParser.parseNotificationMessage(
            """
            +上車：榮總中正樓
            +下車：微笑莊園側門機車道
            +人數：1
            +備註：固400
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("榮總中正樓", result.pickup)
        assertEquals("微笑莊園側門機車道", result.destination)
    }

    @Test
    fun acceptsChildAmusementParkPickupPhrase() {
        val result = OrderParser.parseNotificationMessage(
            """
            18:15 科博館近兒童新樂園正門口
            [D_TAG]：馬偕護專三芝舊棟宿舍
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("科博館近兒童新樂園正門口", result.pickup)
        assertEquals("馬偕護專三芝舊棟宿舍", result.destination)
    }

    @Test
    fun acceptsMilanVillaPickupWithStandaloneDestinationCue() {
        val result = OrderParser.parseNotificationMessage(
            """
            真 : 米蘭山莊
            到
            新春街85巷（首鼎）
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("米蘭山莊", result.pickup)
        assertEquals("新春街85巷（首鼎）", result.destination)
    }

    @Test
    fun parsesInformalLabeledHourDotTimeWithoutRemarkLeak() {
        val result = OrderParser.parseNotificationMessage(
            """
            MW市區單
            時間：10.
            [P_TAG]●台北大巨蛋
            [D_TAG]：板橋
            備註：無
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("10:00", result.orderTime)
        assertTrue(!result.remarks.contains("時間"))
    }

    @Test
    fun parsesInformalLabeledChineseHourTimeWithoutRemarkLeak() {
        val result = OrderParser.parseNotificationMessage(
            """
            時間：10點
            [P_TAG]：榮總中正樓
            [D_TAG]：淡水
            備註：固400
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("10:00", result.orderTime)
        assertTrue(!result.remarks.contains("時間"))
        assertTrue(result.remarks.contains("固400"))
    }

    @Test
    fun keepsFourDigitReservationTime() {
        val result = OrderParser.parseNotificationMessage(
            """
            時間：1000
            [P_TAG]：白沙灣
            [D_TAG]：林口
            備註：
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("1000", result.orderTime)
    }

    @Test
    fun ignoresBareAddressContinuationFragmentWithoutOrderCue() {
        val results = OrderParser.parseNotificationMessage(
            """
            淡水區中山北路二段189巷30號
            💼2人2行李
            """.trimIndent()
        )

        assertTrue(results.isEmpty())
    }

    @Test
    fun keepsMultiDropoffAirportOrderAsSingleOrderWithLandmarkAddressContinuation() {
        val result = OrderParser.parseNotificationMessage(
            """
            1930
            松山機場(B7-8618)
            ⬇️淡水區中興里水源街一段82號
            ⬇️公園居
            淡水區中山北路二段189巷30號
            💼2人2行李
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("1930", result.orderTime)
        assertEquals("松山機場(B7-8618)", result.pickup)
        assertEquals(
            "淡水區中興里水源街一段82號 / 公園居 淡水區中山北路二段189巷30號",
            result.destination
        )
        assertTrue(result.remarks.contains("2人2行李"))
        assertTrue(result.matchedRules.contains("destination_landmark_address_continuation"))
        assertEquals(EvidenceConfidence.MEDIUM, result.pickupConfidence)
        assertEquals(EvidenceConfidence.MEDIUM, result.dropoffConfidence)
        assertEquals(2, result.dropoffCandidates.size)
        assertEquals("淡水區中興里水源街一段82號", result.dropoffCandidates[0].text)
        assertEquals("公園居 淡水區中山北路二段189巷30號", result.dropoffCandidates[1].text)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R6))
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R5))
    }

    @Test
    fun keepsUnlabeledTwoLocationOrderWithoutPickupDestinationWords() {
        val result = OrderParser.parseNotificationMessage(
            """
            松山機場
            水源街一段82號
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("松山機場", result.pickup)
        assertEquals("水源街一段82號", result.destination)
    }

    @Test
    fun keepsBareAddressWithDestinationDistrictWithoutLabels() {
        val result = OrderParser.parseNotificationMessage(
            """
            板橋文化路63號
            中山
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("板橋文化路63號", result.pickup)
        assertEquals("中山", result.destination)
    }

    @Test
    fun mapsTamsuiJunjueAliasesToNavigationAddressWhenAddressIsMissing() {
        val result = OrderParser.parseNotificationMessage("ㄅ : 淡水尊爵[D_TAG]三重 80/20").single()

        assertNull(result.failureReason)
        assertEquals("淡水尊爵", result.pickup)
        assertEquals("淡水北投子1-5號", result.pickupNavigationTarget)
    }

    @Test
    fun keepsExplicitAddressAfterTamsuiJunjueAliasAsNavigationTarget() {
        val result = OrderParser.parseNotificationMessage(
            """
            尊爵KTV
            淡水北投子1之15號
            [D_TAG]三重
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("尊爵KTV", result.pickup)
        assertEquals("淡水北投子1之15號", result.pickupNavigationTarget)
    }

    @Test
    fun doesNotUseDestinationLineAsTamsuiJunjueNavigationTarget() {
        val result = OrderParser.parseNotificationMessage(
            """
            尊爵KTV
            [D_TAG]三重 80/20
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("尊爵KTV", result.pickup)
        assertEquals("三重 80/20", result.destination)
        assertEquals("淡水北投子1-5號", result.pickupNavigationTarget)
    }

    @Test
    fun keepsTimedPickupOnlyDispatchAsManualReviewRiskOrder() {
        val result = OrderParser.parseNotificationMessage(
            """
            1545
            三芝馬偕護專舊棟

            ➖➖♡𝐊𝐊•派車單♡➖➖
                ⁵⁰⁄₂₀ 🈚️𝟰km內𝟭𝟯𝟬
              𝟯𝟬𝟬⇪𝟭𝟬%  ◍  𝟲𝟬𝟬⇪𝟭𝟱%
               ⭆加入主群免回金🔅
               ⭆誠徵優質司機🔥🔥
            ☾客上：未指定請走最短路線
               ☾客下：請主動私回金🙏🏻
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("1545", result.orderTime)
        assertEquals("三芝馬偕護專舊棟", result.pickup)
        assertEquals("", result.destination)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R3))
    }

    @Test
    fun parsesDownTriangleDestinationMarkerFromLiveReport() {
        val result = OrderParser.parseNotificationMessage(
            """
            Y 三峽區二鬮路136巷125號
            🔽龜山
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("三峽區二鬮路136巷125號", result.pickup)
        assertEquals("龜山", result.destination)
    }

    @Test
    fun parsesFleetDashDistrictDestinationWithoutSplittingDoorNumber() {
        val result = OrderParser.parseNotificationMessage("T 19:10蘆洲區中興街95號-大安").single()
        val numberedDoor = OrderParser.parseNotificationMessage(
            """
            T 19:10中山北路一段83巷9號-1
            [D_TAG]泰山
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("蘆洲區中興街95號", result.pickup)
        assertEquals("大安", result.destination)
        assertEquals("中山北路一段83巷9號-1", numberedDoor.pickup)
        assertEquals("泰山", numberedDoor.destination)
    }

    @Test
    fun keepsMay31CompletePickupOnlyOrderOutOfTruncatedBucket() {
        val result = OrderParser.parseNotificationMessage(
            """
            MW市區單
            —————————
            時間：現在
            上車：新莊區幸福路676號
            目地：
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("新莊區幸福路676號", result.pickup)
        assertEquals("", result.destination)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R3))
        assertTrue(!result.riskFlags.contains(OrderRiskFlag.R7))
    }

    @Test
    fun flagsMay31DanglingDestinationCueAsTruncatedEvidence() {
        val result = OrderParser.parseNotificationMessage(
            """
            叫車日期：5/31
            叫車時間：23:10
            [P_TAG]：板橋火車站
            [D_TAG]地
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("板橋火車站", result.pickup)
        assertEquals("", result.destination)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R3))
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R7))
    }

    @Test
    fun flagsMay31IncompletePickupOnlyNotificationAsTruncatedEvidence() {
        val result = OrderParser.parseNotificationMessage(
            """
            叫車日期：529
            叫車時間：22:15
            [P_TAG]：台北市大安區光復南路61
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("台北市大安區光復南路61", result.pickup)
        assertEquals("", result.destination)
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R3))
        assertTrue(result.riskFlags.contains(OrderRiskFlag.R7))
    }

    @Test
    fun ignoresForwardingReservationHeaderAndParsesFleetTimedPickup() {
        val result = OrderParser.parseNotificationMessage(
            """
            ⏰預約 06/26 18:30
            (尚未到轉發時間)
            k 1830 馬偕護專三芝校區新棟門口
            [D_TAG]:淡水捷運站
            備注:一個行李
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("06/26 18:30", result.orderTime)
        assertEquals("馬偕護專三芝校區新棟門口", result.pickup)
        assertEquals("淡水捷運站", result.destination)
    }

    @Test
    fun stripsFleetCodeJoinedToFourDigitTimeBeforePickup() {
        val result = OrderParser.parseNotificationMessage(
            """
            ⏰預約 06/26 17:45
            k1745 林口區湖南里文化三路二段211巷49號
            [D_TAG]中山
            """.trimIndent()
        ).single()

        assertNull(result.failureReason)
        assertEquals("06/26 17:45", result.orderTime)
        assertEquals("林口區湖南里文化三路二段211巷49號", result.pickup)
        assertEquals("中山", result.destination)
    }

}
