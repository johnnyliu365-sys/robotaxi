package com.example.myapplication

internal object HomecomingDistrictMatcher {
    private data class DistrictArea(
        val aliases: List<String>,
        val minLat: Double,
        val maxLat: Double,
        val minLng: Double,
        val maxLng: Double
    ) {
        fun contains(lat: Double, lng: Double): Boolean {
            return lat in minLat..maxLat && lng in minLng..maxLng
        }
    }

    fun matchesAnyKeyword(keywords: List<String>, lat: Double?, lng: Double?): Boolean {
        if (lat == null || lng == null) return false
        if (lat !in 20.0..26.5 || lng !in 118.0..123.5) return false
        return keywords.any { keyword -> matchesKeyword(keyword, lat, lng) }
    }

    fun isCountyCityNameOnly(rawText: String): Boolean {
        val keyword = normalizeCountyCity(rawText)
        if (keyword.length < 2) return false
        return countyCityAliases.any { alias -> normalizeCountyCity(alias) == keyword }
    }

    fun isKnownDistrictNameOnly(rawText: String): Boolean {
        val keyword = normalize(rawText)
        if (keyword.length < 2) return false
        return districtAreas.any { area ->
            area.aliases.any { alias -> normalize(alias) == keyword }
        }
    }

    private fun matchesKeyword(rawKeyword: String, lat: Double, lng: Double): Boolean {
        val keyword = normalize(rawKeyword)
        if (keyword.length < 2) return false
        return districtAreas.any { area ->
            area.contains(lat, lng) && area.aliases.any { alias ->
                val normalizedAlias = normalize(alias)
                normalizedAlias == keyword ||
                    normalizedAlias.contains(keyword) ||
                    keyword.contains(normalizedAlias)
            }
        }
    }

    private fun normalize(value: String): String {
        return value
            .trim()
            .replace("\\s+".toRegex(), "")
            .replace("臺", "台")
            .removeSuffix("區")
            .removeSuffix("鎮")
            .removeSuffix("鄉")
            .removeSuffix("市")
    }

    private fun normalizeCountyCity(value: String): String {
        return value
            .trim()
            .replace("\\s+".toRegex(), "")
            .replace("臺", "台")
    }

    private val countyCityAliases = setOf(
        "基隆市", "基隆",
        "臺北市", "台北市", "臺北", "台北",
        "新北市", "新北",
        "桃園市", "桃園",
        "新竹縣", "新竹市", "新竹",
        "苗栗縣", "苗栗",
        "臺中市", "台中市", "臺中", "台中",
        "彰化縣", "彰化",
        "南投縣", "南投",
        "雲林縣", "雲林",
        "嘉義縣", "嘉義市", "嘉義",
        "臺南市", "台南市", "臺南", "台南",
        "高雄市", "高雄",
        "屏東縣", "屏東",
        "宜蘭縣", "宜蘭",
        "花蓮縣", "花蓮",
        "臺東縣", "台東縣", "臺東", "台東",
        "澎湖縣", "澎湖",
        "金門縣", "金門",
        "連江縣", "連江", "馬祖"
    )

    private val districtAreas = listOf(
        DistrictArea(listOf("基隆市暖暖區", "暖暖區", "暖暖"), 25.052470, 25.113543, 121.719556, 121.775703),
        DistrictArea(listOf("臺北市大安區", "台北市大安區", "大安區", "大安"), 25.007761, 25.045463, 121.521744, 121.565951),
        DistrictArea(listOf("臺北市文山區", "台北市文山區", "文山區", "文山"), 24.960500, 25.015494, 121.530514, 121.620017),
        DistrictArea(listOf("新北市永和區", "永和區", "永和"), 24.993365, 25.021835, 121.494035, 121.533906),
        DistrictArea(listOf("新北市新店區", "新店區", "新店"), 24.861753, 24.995133, 121.457406, 121.610567),
        DistrictArea(listOf("新北市土城區", "土城區", "土城"), 24.935579, 24.996344, 121.407568, 121.481830),
        DistrictArea(listOf("新北市蘆洲區", "蘆洲區", "蘆洲"), 25.072722, 25.103164, 121.454632, 121.491148),
        DistrictArea(listOf("新北市五股區", "五股區", "五股"), 25.060810, 25.132271, 121.400012, 121.470995),
        DistrictArea(listOf("新北市坪林區", "坪林區", "坪林"), 24.838846, 24.985494, 121.644662, 121.794091),
        DistrictArea(listOf("新北市平溪區", "平溪區", "平溪"), 24.973995, 25.077307, 121.701063, 121.816879),
        DistrictArea(listOf("新北市烏來區", "烏來區", "烏來"), 24.673223, 24.893790, 121.423301, 121.707526),
        DistrictArea(listOf("新北市淡水區", "淡水區", "淡水"), 25.122940, 25.244342, 121.403908, 121.522556),
        DistrictArea(listOf("新北市瑞芳區", "瑞芳區", "瑞芳"), 25.042019, 25.136306, 121.749988, 121.926791),
        DistrictArea(listOf("新北市林口區", "林口區", "林口"), 25.062557, 25.140168, 121.282690, 121.414994),
        DistrictArea(listOf("新北市三芝區", "三芝區", "三芝"), 25.179119, 25.282772, 121.445816, 121.565988),
        DistrictArea(listOf("新北市八里區", "八里區", "八里"), 25.079860, 25.175546, 121.365794, 121.460935),
        DistrictArea(listOf("桃園市蘆竹區", "蘆竹區", "蘆竹"), 24.987062, 25.123613, 121.232169, 121.355101),
        DistrictArea(listOf("桃園市龜山區", "龜山區", "龜山"), 24.976799, 25.066116, 121.293600, 121.412174),
        DistrictArea(listOf("桃園市復興區", "復興區", "復興"), 24.586511, 24.845887, 121.243176, 121.479996),
        DistrictArea(listOf("桃園市大溪區", "大溪區", "大溪"), 24.803447, 24.938473, 121.243093, 121.358147),
        DistrictArea(listOf("桃園市八德區", "八德區", "八德"), 24.908880, 24.987081, 121.251816, 121.331606),
        DistrictArea(listOf("桃園市桃園區", "桃園區", "桃園"), 24.961170, 25.033168, 121.259637, 121.332391),
        DistrictArea(listOf("桃園市大園區", "大園區", "大園"), 25.000965, 25.123177, 121.152042, 121.273252),
        DistrictArea(listOf("桃園市楊梅區", "楊梅區", "楊梅"), 24.872075, 24.959151, 121.057571, 121.189079),
        DistrictArea(listOf("基隆市七堵區", "七堵區", "七堵"), 25.054955, 25.155764, 121.626799, 121.730474),
        DistrictArea(listOf("基隆市仁愛區", "仁愛區", "仁愛"), 25.105938, 25.135712, 121.731958, 121.755511),
        DistrictArea(listOf("基隆市信義區", "信義區", "信義"), 25.110120, 25.145024, 121.746238, 121.798842),
        DistrictArea(listOf("基隆市中正區", "中正區", "中正"), 25.121766, 25.633370, 121.741988, 122.109152),
        DistrictArea(listOf("基隆市中山區", "中山區", "中山"), 25.128793, 25.167317, 121.709851, 121.756651),
        DistrictArea(listOf("基隆市安樂區", "安樂區", "安樂"), 25.111587, 25.176562, 121.677597, 121.736414),
        DistrictArea(listOf("新北市三峽區", "三峽區", "三峽"), 24.790064, 24.952139, 121.317656, 121.497189),
        DistrictArea(listOf("新北市鶯歌區", "鶯歌區", "鶯歌"), 24.928040, 24.982317, 121.315781, 121.382267),
        DistrictArea(listOf("新北市中和區", "中和區", "中和"), 24.963325, 25.015760, 121.464224, 121.531799),
        DistrictArea(listOf("新北市樹林區", "樹林區", "樹林"), 24.942522, 25.020321, 121.361407, 121.432025),
        DistrictArea(listOf("新北市深坑區", "深坑區", "深坑"), 24.969284, 25.025627, 121.595640, 121.645720),
        DistrictArea(listOf("新北市板橋區", "板橋區", "板橋"), 24.972081, 25.039834, 121.424439, 121.488803),
        DistrictArea(listOf("新北市石碇區", "石碇區", "石碇"), 24.857421, 25.041887, 121.566342, 121.726829),
        DistrictArea(listOf("新北市新莊區", "新莊區", "新莊"), 24.995218, 25.068815, 121.390682, 121.468687),
        DistrictArea(listOf("新北市泰山區", "泰山區", "泰山"), 25.028755, 25.076678, 121.377049, 121.448453),
        DistrictArea(listOf("新北市三重區", "三重區", "三重"), 25.038522, 25.094765, 121.465136, 121.507031),
        DistrictArea(listOf("新北市雙溪區", "雙溪區", "雙溪"), 24.899673, 25.097333, 121.763636, 121.896814),
        DistrictArea(listOf("新北市貢寮區", "貢寮區", "貢寮"), 24.960719, 25.122313, 121.860644, 122.007503),
        DistrictArea(listOf("新北市汐止區", "汐止區", "汐止"), 25.027436, 25.139705, 121.595495, 121.730088),
        DistrictArea(listOf("新北市萬里區", "萬里區", "萬里"), 25.130211, 25.222720, 121.589360, 121.709658),
        DistrictArea(listOf("新北市金山區", "金山區", "金山"), 25.162953, 25.275759, 121.559205, 121.653778),
        DistrictArea(listOf("新北市石門區", "石門區", "石門"), 25.215010, 25.300303, 121.507661, 121.620768),
        DistrictArea(listOf("桃園市新屋區", "新屋區", "新屋"), 24.935025, 25.017578, 120.982033, 121.165787),
        DistrictArea(listOf("桃園市觀音區", "觀音區", "觀音"), 24.964104, 25.083727, 121.019613, 121.168555),
        DistrictArea(listOf("臺北市信義區", "台北市信義區", "信義區", "信義"), 25.008124, 25.049490, 121.552624, 121.592031),
        DistrictArea(listOf("臺北市萬華區", "台北市萬華區", "萬華區", "萬華"), 25.009201, 25.049752, 121.483634, 121.512403),
        DistrictArea(listOf("臺北市中正區", "台北市中正區", "中正區", "中正"), 25.008669, 25.049854, 121.504135, 121.537065),
        DistrictArea(listOf("臺北市松山區", "台北市松山區", "松山區", "松山"), 25.044429, 25.076290, 121.538567, 121.580070),
        DistrictArea(listOf("臺北市大同區", "台北市大同區", "大同區", "大同"), 25.048270, 25.080792, 121.504642, 121.522501),
        DistrictArea(listOf("臺北市中山區", "台北市中山區", "中山區", "中山"), 25.044623, 25.092874, 121.518658, 121.572508),
        DistrictArea(listOf("臺北市士林區", "台北市士林區", "士林區", "士林"), 25.074202, 25.195350, 121.457150, 121.607832),
        DistrictArea(listOf("臺北市北投區", "台北市北投區", "北投區", "北投"), 25.095803, 25.210141, 121.458793, 121.576108),
        DistrictArea(listOf("桃園市中壢區", "中壢區", "中壢"), 24.925069, 25.028490, 121.151455, 121.266870),
        DistrictArea(listOf("桃園市龍潭區", "龍潭區", "龍潭"), 24.799378, 24.894117, 121.149970, 121.267811),
        DistrictArea(listOf("桃園市平鎮區", "平鎮區", "平鎮"), 24.872488, 24.971305, 121.176975, 121.258226),
        DistrictArea(listOf("臺北市南港區", "台北市南港區", "南港區", "南港"), 25.012230, 25.064514, 121.578043, 121.665925),
        DistrictArea(listOf("臺北市內湖區", "台北市內湖區", "內湖區", "內湖"), 25.051760, 25.115150, 121.552173, 121.628615),
    )
}
