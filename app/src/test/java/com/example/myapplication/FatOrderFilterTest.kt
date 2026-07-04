package com.example.myapplication

import org.junit.Assert.assertFalse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FatOrderFilterTest {
    private fun order(
        pickup: String,
        dropoff: String,
        pickupLat: Double = 25.0330,
        pickupLng: Double = 121.5654,
        dropoffLat: Double = 25.1710,
        dropoffLng: Double = 121.4430,
        isLikelyTruncated: Boolean = false
    ): CapturedOrder {
        return CapturedOrder(
            id = "fat-test-${pickup.hashCode()}-${dropoff.hashCode()}",
            groupName = "test",
            dispatcher = "dispatcher",
            fullContent = "$pickup -> $dropoff",
            roadName = pickup,
            destination = dropoff,
            timestamp = 1L,
            lat = pickupLat,
            lng = pickupLng,
            dropoffLat = dropoffLat,
            dropoffLng = dropoffLng,
            isLikelyTruncated = isLikelyTruncated
        )
    }

    @Test
    fun countyCityOnlyDropoffNeverQualifiesAsFatOrder() {
        val candidate = order(
            pickup = "新北市新莊區四維路141巷6號",
            dropoff = "新北"
        )

        assertFalse(OrderRepository.fatOrderQualifies(candidate))
        assertNull(OrderRepository.fatOrderBadgeLabel(candidate))
    }

    @Test
    fun parserResidueLocationNeverQualifiesAsFatOrder() {
        val candidate = order(
            pickup = "的地點是土城立德路2號接待室門口",
            dropoff = "的地方是蘆洲中山二路196巷39號1樓"
        )

        assertFalse(OrderRepository.fatOrderQualifies(candidate))
    }

    @Test
    fun weakLandmarkOnlyLocationsDoNotQualifyAsFatOrder() {
        assertFalse(
            OrderRepository.fatOrderQualifies(
                order(
                    pickup = "馬偕護專三芝校區",
                    dropoff = "彭小兒科"
                )
            )
        )
        assertFalse(
            OrderRepository.fatOrderQualifies(
                order(
                    pickup = "台北灣一期",
                    dropoff = "學府路184號"
                )
            )
        )
    }

    @Test
    fun specificShortDistanceOrderDoesNotQualifyAsFatOrder() {
        val candidate = order(
            pickup = "蘆洲區九芎街139巷14號",
            dropoff = "松江路152號",
            pickupLat = 25.0806,
            pickupLng = 121.4668,
            dropoffLat = 25.0540,
            dropoffLng = 121.5328
        )

        assertFalse(OrderRepository.fatOrderQualifies(candidate))
    }

    @Test
    fun districtOnlyDropoffUsesLongerDistanceThreshold() {
        val shortDistrictCandidate = order(
            pickup = "內湖區瑞光路316巷56號",
            dropoff = "信義區",
            pickupLat = 25.0776,
            pickupLng = 121.5741,
            dropoffLat = 25.0330,
            dropoffLng = 121.5654
        )
        val longDistrictCandidate = order(
            pickup = "台北市信義區基隆路一段398號",
            dropoff = "淡水區",
            pickupLat = 25.0341,
            pickupLng = 121.5606,
            dropoffLat = 25.1710,
            dropoffLng = 121.4430
        )

        assertFalse(OrderRepository.fatOrderQualifies(shortDistrictCandidate))
        assertTrue(OrderRepository.fatOrderQualifies(longDistrictCandidate))
    }

    @Test
    fun specificLongDistanceOrderStillQualifiesAsFatOrder() {
        val candidate = order(
            pickup = "台北市信義區基隆路一段398號",
            dropoff = "新北市淡水區中正東路二段27號",
            pickupLat = 25.0341,
            pickupLng = 121.5606,
            dropoffLat = 25.1679,
            dropoffLng = 121.4499
        )

        assertTrue(OrderRepository.fatOrderQualifies(candidate))
        assertEquals("肥單", OrderRepository.fatOrderBadgeLabel(candidate))
        assertEquals("肥單", OrderRepository.fatOrderDetailText(candidate))
    }

    @Test
    fun mrtStationToFarDistrictQualifiesButNearbyDistrictDoesNot() {
        val tamshuiToXinyi = order(
            pickup = "淡水捷運站",
            dropoff = "信義區",
            pickupLat = 25.1678,
            pickupLng = 121.4450,
            dropoffLat = 25.0330,
            dropoffLng = 121.5654
        )
        val tamshuiToBeitou = order(
            pickup = "淡水捷運站",
            dropoff = "北投區",
            pickupLat = 25.1678,
            pickupLng = 121.4450,
            dropoffLat = 25.1324,
            dropoffLng = 121.5014
        )

        assertTrue(OrderRepository.fatOrderQualifies(tamshuiToXinyi))
        assertEquals("肥單", OrderRepository.fatOrderBadgeLabel(tamshuiToXinyi))
        assertFalse(OrderRepository.fatOrderQualifies(tamshuiToBeitou))
        assertNull(OrderRepository.fatOrderBadgeLabel(tamshuiToBeitou))
    }

    @Test
    fun zhongliToLuzhouManualReportQualifiesAsFatOrder() {
        val candidate = order(
            pickup = "中壢區元化路二段109號",
            dropoff = "蘆洲區中華街175巷100號",
            pickupLat = 24.9623931,
            pickupLng = 121.2205253,
            dropoffLat = 25.0794464,
            dropoffLng = 121.4613292
        )

        assertTrue(OrderRepository.fatOrderQualifies(candidate))
        assertEquals("肥單", OrderRepository.fatOrderBadgeLabel(candidate))
    }

    @Test
    fun shenkengToTamshuiManualReportQualifiesAsFatOrder() {
        val candidate = order(
            pickup = "深坑區北深路二段202巷",
            dropoff = "淡水區中山北路一段281-6號",
            pickupLat = 25.0036,
            pickupLng = 121.6161,
            dropoffLat = 25.1828,
            dropoffLng = 121.4432
        )

        assertTrue(OrderRepository.fatOrderQualifies(candidate))
        assertEquals("肥單", OrderRepository.fatOrderBadgeLabel(candidate))
    }

    @Test
    fun truncatedOrderNeverQualifiesAsFatOrder() {
        val candidate = order(
            pickup = "台北市信義區基隆路一段398號",
            dropoff = "新北市淡水區中正東路二段27號",
            isLikelyTruncated = true
        )

        assertFalse(OrderRepository.fatOrderQualifies(candidate))
    }
}
