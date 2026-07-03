package com.example.myapplication

object SupportLink {
    private const val X = "59225e1d60665726350c1354796d187a381d3a72163c5e22"

    fun url(): String = SecurityPolicy.buildString(X)
}
