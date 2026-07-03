package com.example.myapplication

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityOptions
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.util.Log
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.myapplication.ui.theme.DriverAssistantTheme
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import kotlinx.coroutines.*
import java.util.Locale

class A0 : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        OrderRepository.loadFromDisk(this)
        startTrackingServiceIfAllowed(this)
        setContent { DriverAssistantTheme { MainAppContainer() } }
    }
}

private fun startTrackingServiceIfAllowed(context: Context) {
    if (!OrderRepository.isClientIdentityReady || OrderRepository.authCode.isBlank()) return

    val hasLocation = ContextCompat.checkSelfPermission(
        context,
        Manifest.permission.ACCESS_FINE_LOCATION
    ) == PackageManager.PERMISSION_GRANTED
    if (!hasLocation) return

    val intent = Intent(context, A3::class.java)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        context.startForegroundService(intent)
    } else {
        context.startService(intent)
    }
}

@Composable
fun MainAppContainer() {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val pm = context.getSystemService(Context.POWER_SERVICE) as PowerManager

    val locationLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { isGranted ->
        Log.d("FLOW_LOG", "位置權限: $isGranted")
    }

    var isLocation by remember { 
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) 
    }
    var isNotif by remember { mutableStateOf(isNotificationServiceEnabled(context)) }
    var isAccess by remember { mutableStateOf(isAccessibilityServiceEnabled(context)) }
    var batteryIgnored by remember { mutableStateOf(pm.isIgnoringBatteryOptimizations(context.packageName)) }

    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                isLocation = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                isNotif = isNotificationServiceEnabled(context)
                isAccess = isAccessibilityServiceEnabled(context)
                batteryIgnored = pm.isIgnoringBatteryOptimizations(context.packageName)
                OrderRepository.fetchClientConfig()
                startTrackingServiceIfAllowed(context)
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    LaunchedEffect(OrderRepository.isClientIdentityReady) {
        while (OrderRepository.isClientIdentityReady) {
            OrderRepository.refreshClientConfigIfStale()
            delay(30_000L)
        }
    }

    if (!isLocation || !isNotif || !isAccess || !batteryIgnored) {
        AlertDialog(
            onDismissRequest = { },
            title = { Text("初始化權限檢查") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    BrandBanner(height = 82.dp)
                    Spacer(Modifier.height(12.dp))
                    Text("請依序點擊以開啟必要權限：", fontWeight = FontWeight.Bold)
                    PermissionStatus("位置服務", isLocation)
                    PermissionStatus("通知監聽", isNotif)
                    PermissionStatus("無障礙輔助", isAccess)
                    PermissionStatus("忽略電池優化", batteryIgnored)
                    if (!isAccess) {
                        Spacer(Modifier.height(12.dp))
                        Text(
                            "無障礙修復重點",
                            fontWeight = FontWeight.Bold,
                            color = Color(0xFFE65100)
                        )
                        Text(
                            "看到設定頁後，請只找並打開「司機助手 自動標記」。如果 Motorola 顯示受限制，請先回應用程式資訊右上角三點允許受限制設定，再回來打開這個開關。",
                            fontSize = 14.sp,
                            color = Color(0xFF424242)
                        )
                    }
                }
            },
            confirmButton = {
                Button(onClick = {
                    when {
                        !isLocation -> locationLauncher.launch(Manifest.permission.ACCESS_FINE_LOCATION)
                        !isNotif -> context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                        !isAccess -> context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                        !batteryIgnored -> {
                            @SuppressLint("BatteryLife")
                            val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${context.packageName}"))
                            context.startActivity(intent)
                        }
                    }
                }) { Text("前往設定") }
            }
        )
    }

    val firstLayer = when {
        !OrderRepository.isClientIdentityReady -> 1
        !OrderRepository.hasAcceptedPilotConsent -> 2
        else -> 3
    }
    var currentLayer by remember { mutableIntStateOf(firstLayer) }
    when (currentLayer) {
        1 -> AuthLayerV2 { currentLayer = if (OrderRepository.hasAcceptedPilotConsent) 3 else 2 }
        2 -> PilotConsentLayer { currentLayer = 3 }
        3 -> GroupMappingLayerV2 { currentLayer = 4 }
        4 -> DispatcherLockLayerV2 { currentLayer = 5 }
        5 -> MonitoringLayer(onBack = { currentLayer = 3 }, onOpenFailedRecords = { currentLayer = 6 })
        6 -> FailedParsingLayer(onBack = { currentLayer = 5 })
    }
}

@Composable
fun PermissionStatus(label: String, isGranted: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text("• $label: ", fontSize = 14.sp)
        Text(if(isGranted) "✅ 已開啟" else "❌ 未設定", color = if(isGranted) Color(0xFF4CAF50) else Color(0xFFF44336), fontSize = 14.sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
fun BrandBanner(
    modifier: Modifier = Modifier,
    height: androidx.compose.ui.unit.Dp = 132.dp
) {
    Image(
        painter = painterResource(id = R.drawable.rtx_helper_brand_banner),
        contentDescription = null,
        contentScale = ContentScale.Crop,
        modifier = modifier
            .fillMaxWidth()
            .height(height)
            .clip(RoundedCornerShape(8.dp))
    )
}

@Composable
fun MonitorBrandStrip(
    displayMode: OrderDisplayMode,
    visibleCount: Int,
    totalCount: Int,
    premiumEnabled: Boolean
) {
    val modeText = when (displayMode) {
        OrderDisplayMode.A -> "全部"
        OrderDisplayMode.H -> "歸巢"
        OrderDisplayMode.N -> "附近"
        OrderDisplayMode.F -> "肥單"
    }
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 3.dp),
        shape = RoundedCornerShape(8.dp),
        colors = CardDefaults.cardColors(containerColor = Color(0xFF111820)),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Image(
                painter = painterResource(id = R.drawable.rtx_helper_brand_banner),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .size(36.dp)
                    .clip(RoundedCornerShape(8.dp))
            )
            Column(
                modifier = Modifier
                    .weight(1f)
                    .padding(horizontal = 10.dp)
            ) {
                Text("RTX helper", color = Color(0xFFFFD21F), fontWeight = FontWeight.Black, fontSize = 14.sp)
                Text("模式 $modeText｜顯示 $visibleCount / $totalCount", color = Color(0xFFECEFF1), fontSize = 11.sp)
            }
            Surface(
                shape = RoundedCornerShape(50),
                color = if (premiumEnabled) Color(0xFFFFD21F) else Color(0xFF37474F)
            ) {
                Text(
                    text = if (premiumEnabled) "PRO" else "BASIC",
                    color = if (premiumEnabled) Color(0xFF111820) else Color.White,
                    fontWeight = FontWeight.Bold,
                    fontSize = 11.sp,
                    modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
                )
            }
        }
    }
}

@Composable
fun OrderBadge(
    text: String,
    background: Color,
    foreground: Color = Color.White
) {
    Surface(
        shape = RoundedCornerShape(50),
        color = background,
        tonalElevation = 0.dp
    ) {
        Text(
            text = text,
            color = foreground,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
        )
    }
}

private fun sanitizeAuthCode(input: String): String {
    return input.uppercase(java.util.Locale.ROOT)
        .filter { it in 'A'..'Z' || it in '0'..'9' }
        .take(32)
}

private fun sanitizeGoogleMapsApiKey(input: String): String {
    return input.trim()
        .filter { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '_' || it == '-' }
        .take(128)
}

@Composable
fun AuthLayerV2(onSuccess: () -> Unit) {
    val context = LocalContext.current
    val clipboardManager = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    var tokenInput by remember { mutableStateOf(OrderRepository.authCode) }
    var mapsKeyInput by remember { mutableStateOf(OrderRepository.googleMapsApiKey) }
    var isBinding by remember { mutableStateOf(false) }
    var bindingMessage by remember { mutableStateOf("") }
    val deviceUid = OrderRepository.deviceUid
    val isTokenValid = tokenInput.matches(Regex("[A-Z0-9]{4,32}"))

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        BrandBanner(height = 148.dp)
        Spacer(Modifier.height(18.dp))
        Text("司機助手設定", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        Text("版本 ${OrderRepository.appVersionLabel()}，先輸入 Token 綁定裝置。", fontSize = 14.sp, color = Color.Gray)
        Text(
            "綁定後請先打開通知監聽。APP 會在背景觀察 LINE 通知，把通知裡出現過的群組與派單員列成候選；你勾選群組後才會開始監控。車卡與派單員可以稍後再補。",
            fontSize = 13.sp,
            color = Color.Gray,
            lineHeight = 19.sp,
            modifier = Modifier.padding(top = 10.dp)
        )
        Spacer(Modifier.height(24.dp))

        OutlinedTextField(
            value = tokenInput,
            onValueChange = { tokenInput = sanitizeAuthCode(it) },
            label = { Text("Token") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            isError = tokenInput.isNotEmpty() && !isTokenValid,
            supportingText = { Text("只接受 A-Z / 0-9，長度 4-32。") },
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Characters,
                keyboardType = KeyboardType.Ascii
            ),
            trailingIcon = { Icon(Icons.Default.Settings, null) }
        )

        Spacer(Modifier.height(10.dp))

        OutlinedTextField(
            value = deviceUid,
            onValueChange = {},
            label = { Text("本機 UID") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            readOnly = true,
            trailingIcon = {
                IconButton(onClick = {
                    clipboardManager.setText(AnnotatedString(deviceUid))
                    Toast.makeText(context, "UID 已複製", Toast.LENGTH_SHORT).show()
                }) {
                    Icon(Icons.Default.Check, null)
                }
            }
        )

        Spacer(Modifier.height(10.dp))

        OutlinedTextField(
            value = mapsKeyInput,
            onValueChange = { mapsKeyInput = sanitizeGoogleMapsApiKey(it) },
            label = { Text("Google Maps API Key") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            supportingText = { Text("選填。正式 Token 可由後端提供預設 Key；自備 Key 可覆蓋。") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii),
            visualTransformation = PasswordVisualTransformation(),
            trailingIcon = { Icon(Icons.Default.Settings, null) }
        )

        Spacer(Modifier.height(24.dp))
        if (bindingMessage.isNotBlank()) {
            Text(
                bindingMessage,
                color = if (bindingMessage.contains("成功")) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                fontSize = 13.sp
            )
            Spacer(Modifier.height(8.dp))
        }
        Button(
            onClick = {
                OrderRepository.authCode = tokenInput.trim()
                OrderRepository.googleMapsApiKey = mapsKeyInput.trim()
                isBinding = true
                bindingMessage = "正在連線後端綁定裝置..."
                scope.launch {
                    val (success, message) = withContext(Dispatchers.IO) {
                        OrderRepository.bindDeviceIdentityBlocking(context)
                    }
                    isBinding = false
                    bindingMessage = message
                    Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
                    if (success) {
                        startTrackingServiceIfAllowed(context)
                        onSuccess()
                    }
                }
            },
            modifier = Modifier.fillMaxWidth(),
            enabled = isTokenValid && !isBinding
        ) {
            Text(if (isBinding) "綁定中..." else "綁定並繼續")
        }
    }
}

@Composable
fun AuthLayer(onSuccess: () -> Unit) {
    val context = LocalContext.current
    val clipboardManager = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    var tokenInput by remember { mutableStateOf(OrderRepository.authCode) }
    var mapsKeyInput by remember { mutableStateOf(OrderRepository.googleMapsApiKey) }
    var isBinding by remember { mutableStateOf(false) }
    var bindingMessage by remember { mutableStateOf("") }
    val deviceUid = OrderRepository.deviceUid
    val isTokenValid = tokenInput.matches(Regex("[A-Z0-9]{4,32}"))

    Column(Modifier.fillMaxSize().padding(32.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Icon(Icons.Default.Settings, contentDescription = null, modifier = Modifier.size(64.dp), tint = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(16.dp))
        Text("司機助手", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        Text("封測版 ${OrderRepository.appVersionLabel()}：Token / UID / ETA 設定", fontSize = 14.sp, color = Color.Gray)
        Spacer(Modifier.height(24.dp))

        OutlinedTextField(
            value = tokenInput,
            onValueChange = {
                tokenInput = sanitizeAuthCode(it)
            },
            label = { Text("測試 Token") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            isError = tokenInput.isNotEmpty() && !isTokenValid,
            supportingText = { Text("A-Z / 0-9，4-32 字元") },
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Characters,
                keyboardType = KeyboardType.Ascii
            ),
            trailingIcon = { Icon(Icons.Default.Settings, null) }
        )

        Spacer(Modifier.height(10.dp))

        OutlinedTextField(
            value = deviceUid,
            onValueChange = {},
            label = { Text("手機 UID") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            readOnly = true,
            trailingIcon = {
                IconButton(onClick = {
                    clipboardManager.setText(AnnotatedString(deviceUid))
                    Toast.makeText(context, "UID 已複製", Toast.LENGTH_SHORT).show()
                }) {
                    Icon(Icons.Default.Check, null)
                }
            }
        )

        Spacer(Modifier.height(10.dp))

        OutlinedTextField(
            value = mapsKeyInput,
            onValueChange = {
                mapsKeyInput = sanitizeGoogleMapsApiKey(it)
            },
            label = { Text("Google Maps API Key") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            supportingText = { Text("可留空使用後台提供的 ETA Key；如有個人 Key 可自行填入") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii),
            visualTransformation = PasswordVisualTransformation(),
            trailingIcon = { Icon(Icons.Default.Settings, null) }
        )

        Spacer(Modifier.height(24.dp))
        if (bindingMessage.isNotBlank()) {
            Text(
                bindingMessage,
                color = if (bindingMessage.contains("成功")) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                fontSize = 13.sp
            )
            Spacer(Modifier.height(8.dp))
        }
        Button(
            onClick = {
                OrderRepository.authCode = tokenInput.trim()
                OrderRepository.googleMapsApiKey = mapsKeyInput.trim()
                isBinding = true
                bindingMessage = "正在連線後端綁定裝置..."
                scope.launch {
                    val (success, message) = withContext(Dispatchers.IO) {
                        OrderRepository.bindDeviceIdentityBlocking(context)
                    }
                    isBinding = false
                    bindingMessage = message
                    Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
                    if (success) {
                        startTrackingServiceIfAllowed(context)
                        onSuccess()
                    }
                }
            },
            modifier = Modifier.fillMaxWidth(),
            enabled = isTokenValid && !isBinding
        ) {
            Text(if (isBinding) "綁定中..." else "儲存並開始作業")
        }
    }
}

@Composable
fun PilotConsentLayer(onAccepted: () -> Unit) {
    val context = LocalContext.current
    var checked by remember { mutableStateOf(false) }
    val consentItems = listOf(
        "本測試為封閉測試，目的為驗證派單解析、通知擷取、ETA 計算與車隊調度資料邏輯。",
        "開啟通知存取後，APP 會讀取 LINE 通知中的派單文字、群組資訊與解析失敗內容，用於改善規則與報修分類。",
        "GPS 與陀螺儀資料只在已完成設定且使用 APP 時回傳；APP 縮小時可繼續回傳，從最近任務手動滑掉 APP 會停止回傳。",
        "上傳資料會包含測試 Token、手機 UID、訂單文字、解析結果、報修內容，以及 APP 使用期間的定位與感測資料。",
        "ETA 可能使用測試者自行輸入的 Google Maps API Key，或由後台依測試 Token 提供的測試 Key；若無可用 Key，ETA 會退回手動選項。",
        "測試資料僅供本測試開發、除錯、資料清洗與調度模型驗證使用，不作為正式營運承諾或安全保證。",
        "測試者可隨時停止使用、移除權限、滑掉 APP 或解除安裝；停止後可能無法繼續提供即時解析、ETA 與探針資料。"
    )

    Column(Modifier.fillMaxSize().padding(24.dp)) {
        Text("測試參與同意", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        Text("請閱讀以下內容，勾選同意後才能進入測試流程。", fontSize = 14.sp, color = Color.Gray)
        Spacer(Modifier.height(16.dp))

        LazyColumn(Modifier.weight(1f).fillMaxWidth()) {
            items(consentItems) { item ->
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
                    verticalAlignment = Alignment.Top
                ) {
                    Text("•", fontSize = 18.sp, modifier = Modifier.padding(end = 8.dp))
                    Text(item, fontSize = 15.sp, lineHeight = 22.sp)
                }
            }
        }

        HorizontalDivider(Modifier.padding(vertical = 12.dp), thickness = 0.5.dp)
        Row(
            modifier = Modifier.fillMaxWidth().clickable { checked = !checked },
            verticalAlignment = Alignment.CenterVertically
        ) {
            Checkbox(checked = checked, onCheckedChange = { checked = it })
            Text("我已閱讀並同意參與本次司機助手測試", fontSize = 15.sp, fontWeight = FontWeight.Bold)
        }
        Button(
            onClick = {
                OrderRepository.hasAcceptedPilotConsent = true
                OrderRepository.pilotConsentAcceptedAt =
                    java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss", java.util.Locale.getDefault()).format(java.util.Date())
                OrderRepository.saveSettings(context)
                OrderRepository.sendLogToServer(
                    WireLog.PILOT_CONSENT,
                    "c1=${OrderRepository.pilotConsentAcceptedAt}; c2=${OrderRepository.authCode}; c3=${OrderRepository.deviceUid}"
                )
                onAccepted()
            },
            modifier = Modifier.fillMaxWidth().padding(top = 12.dp),
            enabled = checked
        ) {
            Text("同意並繼續")
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun GroupMappingLayerV2(onNext: () -> Unit) {
    val context = LocalContext.current
    var nInput by remember { mutableStateOf("") }
    var carCardInput by remember { mutableStateOf("") }
    var tagInput by remember { mutableStateOf(OrderRepository.userTag) }
    var showCarCardInput by remember { mutableStateOf(false) }
    var editingGroup by remember { mutableStateOf<Pair<String, String>?>(null) }
    var editingCarCard by remember { mutableStateOf("") }

    val candidateGroups = OrderRepository.notificationGroupCandidates.filter { candidate ->
        OrderRepository.groupMappings.none { configured ->
            NotificationIdentityResolver.matchesConfiguredGroup(candidate, configured.first)
        }
    }

    Column(Modifier.fillMaxSize().padding(24.dp)) {
        editingGroup?.let { target ->
            AlertDialog(
                onDismissRequest = { editingGroup = null },
                title = { Text("編輯車卡") },
                text = {
                    Column {
                        Text(target.first, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(8.dp))
                        OutlinedTextField(
                            value = editingCarCard,
                            onValueChange = { editingCarCard = it },
                            label = { Text("車卡文字") },
                            supportingText = { Text("可留空。下方已監控群組點一下即可再修改。") },
                            modifier = Modifier.fillMaxWidth(),
                            minLines = 4,
                            maxLines = 8
                        )
                    }
                },
                confirmButton = {
                    TextButton(onClick = {
                        val index = OrderRepository.groupMappings.indexOf(target)
                        if (index >= 0) {
                            OrderRepository.groupMappings[index] = target.first to editingCarCard.trim()
                            OrderRepository.saveSettings(context)
                        }
                        editingGroup = null
                    }) {
                        Text("儲存")
                    }
                },
                dismissButton = {
                    TextButton(onClick = { editingGroup = null }) {
                        Text("取消")
                    }
                }
            )
        }
        Text("1. 選擇監控群組", fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(
            "先到 Android 設定打開本 APP 的通知監聽，再讓 LINE 收到幾則群組通知。APP 會把通知裡出現過的群組列在候選清單；只勾選派單群。",
            fontSize = 12.sp,
            color = Color.Gray,
            lineHeight = 18.sp
        )
        Spacer(Modifier.height(8.dp))

        OutlinedTextField(
            value = tagInput,
            onValueChange = {
                tagInput = it
                OrderRepository.userTag = it
                OrderRepository.saveSettings(context)
            },
            label = { Text("你在群組內被標記的名稱") },
            supportingText = { Text("例如 LINE 顯示名稱。用於判斷 @你 的訊息。") },
            modifier = Modifier.fillMaxWidth(),
            trailingIcon = { Icon(Icons.Default.Person, null) }
        )

        Spacer(Modifier.height(12.dp))
        Text("通知候選群組", fontWeight = FontWeight.Bold)
        if (candidateGroups.isEmpty()) {
            Text(
                "尚未看到候選。請確認通知監聽已開啟，然後等待 LINE 群組通知出現。",
                fontSize = 12.sp,
                color = Color.Gray,
                modifier = Modifier.padding(top = 4.dp, bottom = 8.dp)
            )
        } else {
            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 190.dp)
                    .padding(top = 6.dp)
            ) {
                items(candidateGroups) { candidate ->
                    ListItem(
                        modifier = Modifier.combinedClickable(
                            onClick = {
                                OrderRepository.groupMappings.add(candidate to "")
                                OrderRepository.notificationGroupCandidates.remove(candidate)
                                OrderRepository.saveSettings(context)
                            },
                            onLongClick = {
                                OrderRepository.rejectNotificationGroupCandidate(context, candidate)
                                Toast.makeText(context, "已刪除候選群組", Toast.LENGTH_SHORT).show()
                            }
                        ),
                        headlineContent = { Text(candidate, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                        supportingContent = { Text("來自 LINE 通知候選", fontSize = 12.sp, color = Color.Gray) },
                        trailingContent = {
                            Button(onClick = {
                                OrderRepository.groupMappings.add(candidate to "")
                                OrderRepository.notificationGroupCandidates.remove(candidate)
                                OrderRepository.saveSettings(context)
                            }) {
                                Text("加入")
                            }
                        }
                    )
                    HorizontalDivider(thickness = 0.5.dp)
                }
            }
        }

        HorizontalDivider(Modifier.padding(vertical = 12.dp), thickness = 0.5.dp)
        Text("手動新增群組", fontWeight = FontWeight.Bold)
        OutlinedTextField(
            value = nInput,
            onValueChange = { nInput = it },
            label = { Text("LINE 群組名稱") },
            supportingText = { Text("候選沒出現時才手動輸入。") },
            modifier = Modifier.fillMaxWidth()
        )
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.fillMaxWidth().padding(top = 4.dp)
        ) {
            Checkbox(checked = showCarCardInput, onCheckedChange = { showCarCardInput = it })
            Text("現在填車卡（選填）", fontSize = 13.sp)
        }
        if (showCarCardInput) {
            OutlinedTextField(
                value = carCardInput,
                onValueChange = { carCardInput = it },
                label = { Text("車卡文字") },
                supportingText = { Text("可稍後再補，不影響群組候選與訂單監控。") },
                modifier = Modifier.fillMaxWidth(),
                minLines = 4,
                maxLines = 8
            )
        }
        Button(onClick = {
            if (nInput.isNotBlank()) {
                val group = nInput.trim()
                if (OrderRepository.groupMappings.none { NotificationIdentityResolver.matchesConfiguredGroup(group, it.first) }) {
                    OrderRepository.groupMappings.add(group to carCardInput.trim())
                    OrderRepository.saveSettings(context)
                }
                nInput = ""
                carCardInput = ""
                showCarCardInput = false
            }
        }, Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("新增監控群組") }

        Text("已監控群組", fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 12.dp))
        LazyColumn(Modifier.weight(1f).padding(top = 4.dp)) {
            items(OrderRepository.groupMappings) { item ->
                ListItem(
                    modifier = Modifier.clickable {
                        editingGroup = item
                        editingCarCard = item.second
                    },
                    headlineContent = { Text(item.first, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                    supportingContent = {
                        Text(
                            if (item.second.isBlank()) "車卡稍後補" else item.second.lineSequence().firstOrNull().orEmpty(),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            color = Color.Gray
                        )
                    },
                    trailingContent = {
                        IconButton(onClick = {
                            OrderRepository.groupMappings.remove(item)
                            OrderRepository.saveSettings(context)
                        }) {
                            Icon(Icons.Default.Delete, null, tint = Color(0xFFE91E63))
                        }
                    }
                )
                HorizontalDivider(thickness = 0.5.dp)
            }
        }
        Button(onClick = onNext, Modifier.fillMaxWidth(), enabled = OrderRepository.groupMappings.any { it.first.isNotBlank() }) {
            Text("下一步")
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun DispatcherLockLayerV2(onNext: () -> Unit) {
    val context = LocalContext.current
    var dName by remember { mutableStateOf("") }
    val dispatcherCandidates = OrderRepository.notificationDispatcherCandidates.filter { candidate ->
        OrderRepository.groupMappings.any { configured ->
            NotificationIdentityResolver.matchesConfiguredGroup(candidate.first, configured.first)
        } && OrderRepository.allowedDispatchers.none { it == candidate.second }
    }

    Column(Modifier.fillMaxSize().padding(24.dp)) {
        Text("2. 派單員白名單（可稍後補）", fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(
            "派單員會換班，這一步可以先略過。若候選有出現，可先加入常見派單員；沒有白名單時，已監控群組的清楚訂單仍可進網格，但 @你 自動回覆會保持保守。",
            fontSize = 12.sp,
            color = Color.Gray,
            lineHeight = 18.sp
        )
        Spacer(Modifier.height(8.dp))

        if (dispatcherCandidates.isNotEmpty()) {
            Text("通知候選派單員", fontWeight = FontWeight.Bold)
            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 180.dp)
                    .padding(top = 6.dp)
            ) {
                items(dispatcherCandidates) { item ->
                    ListItem(
                        modifier = Modifier.combinedClickable(
                            onClick = {
                                if (OrderRepository.allowedDispatchers.none { it == item.second }) {
                                    OrderRepository.allowedDispatchers.add(item.second)
                                    OrderRepository.saveSettings(context)
                                }
                            },
                            onLongClick = {
                                OrderRepository.rejectNotificationDispatcherCandidate(context, item.first, item.second)
                                Toast.makeText(context, "已刪除候選派單員", Toast.LENGTH_SHORT).show()
                            }
                        ),
                        headlineContent = { Text(item.second, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                        supportingContent = { Text("${item.first}｜短按加入，長按刪除候選", maxLines = 1, overflow = TextOverflow.Ellipsis, color = Color.Gray) },
                        trailingContent = {
                            Button(onClick = {
                                if (OrderRepository.allowedDispatchers.none { it == item.second }) {
                                    OrderRepository.allowedDispatchers.add(item.second)
                                    OrderRepository.saveSettings(context)
                                }
                            }) {
                                Text("加入")
                            }
                        }
                    )
                    HorizontalDivider(thickness = 0.5.dp)
                }
            }
            Spacer(Modifier.height(12.dp))
        }

        OutlinedTextField(
            value = dName,
            onValueChange = { dName = it },
            label = { Text("手動新增派單員名稱") },
            supportingText = { Text("可填 LINE 顯示名稱；可保留空白稍後補。") },
            modifier = Modifier.fillMaxWidth()
        )
        Button(onClick = {
            if (dName.isNotBlank()) {
                val name = dName.trim()
                if (OrderRepository.allowedDispatchers.none { it == name }) {
                    OrderRepository.allowedDispatchers.add(name)
                    OrderRepository.saveSettings(context)
                }
                dName = ""
            }
        }, Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("新增派單員") }

        Text("已加入派單員", fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 12.dp))
        LazyColumn(Modifier.weight(1f).padding(top = 4.dp)) {
            items(OrderRepository.allowedDispatchers) { item ->
                ListItem(
                    headlineContent = { Text(item, fontWeight = FontWeight.Bold) },
                    trailingContent = {
                        IconButton(onClick = {
                            OrderRepository.allowedDispatchers.remove(item)
                            OrderRepository.saveSettings(context)
                        }) {
                            Icon(Icons.Default.Delete, null, tint = Color(0xFFE91E63))
                        }
                    }
                )
                HorizontalDivider(thickness = 0.5.dp)
            }
        }
        Button(onClick = onNext, Modifier.fillMaxWidth()) { Text("進入監控") }
    }
}

@Composable
fun GroupMappingLayer(onNext: () -> Unit) {
    val context = LocalContext.current
    var nInput by remember { mutableStateOf("") }
    var carCardInput by remember { mutableStateOf("") }
    var tagInput by remember { mutableStateOf(OrderRepository.userTag) }
    var showCarCardInput by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize().padding(24.dp)) {
        Text("1. 選擇監控群組", fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(
            "先填 LINE 通知上看到的群組名稱。車卡可稍後補，不會影響訂單進網格。",
            fontSize = 12.sp,
            color = Color.Gray
        )
        Spacer(Modifier.height(8.dp))
        
        OutlinedTextField(
            value = tagInput, 
            onValueChange = { tagInput = it; OrderRepository.userTag = it; OrderRepository.saveSettings(context) }, 
            label = { Text("個人標記名稱 (你在群組內的名稱)") },
            modifier = Modifier.fillMaxWidth(),
            trailingIcon = { Icon(Icons.Default.Person, null) }
        )
        Spacer(Modifier.height(16.dp))
        
        OutlinedTextField(
            value = nInput,
            onValueChange = { nInput = it },
            label = { Text("LINE 群組名稱") },
            supportingText = { Text("請填通知上看到的群組名稱，避免只填太短的關鍵字。") },
            modifier = Modifier.fillMaxWidth()
        )
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.fillMaxWidth().padding(top = 4.dp)
        ) {
            Checkbox(checked = showCarCardInput, onCheckedChange = { showCarCardInput = it })
            Text("現在填車卡（選填）", fontSize = 13.sp)
        }
        if (showCarCardInput) {
            OutlinedTextField(
                value = carCardInput,
                onValueChange = { carCardInput = it },
                label = { Text("此群組車卡（可留空）") },
                supportingText = { Text("車卡只用於後續補強，不作為初始設定門檻。") },
                modifier = Modifier.fillMaxWidth(),
                minLines = 4,
                maxLines = 8
            )
        }
        Button(onClick = {
            if(nInput.isNotEmpty()) {
                OrderRepository.groupMappings.add(nInput.trim() to carCardInput.trim())
                OrderRepository.saveSettings(context)
                nInput=""
                carCardInput=""
                showCarCardInput = false
            }
        }, Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("新增鎖定群組") }
        
        LazyColumn(Modifier.weight(1f).padding(top = 16.dp)) {
            items(OrderRepository.groupMappings) { item ->
                ListItem(
                    headlineContent = { Text(item.first, fontWeight = FontWeight.Bold) },
                    supportingContent = {
                        Text(
                            if (item.second.isBlank()) "車卡稍後補" else item.second.lineSequence().firstOrNull().orEmpty(),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            color = Color.Gray
                        )
                    },
                    trailingContent = { IconButton(onClick = { OrderRepository.groupMappings.remove(item); OrderRepository.saveSettings(context) }) { Icon(Icons.Default.Delete, null, tint = Color(0xFFE91E63)) } }
                )
                HorizontalDivider(thickness = 0.5.dp)
            }
        }
        Button(onClick = onNext, Modifier.fillMaxWidth()) { Text("下一步") }
    }
}

@Composable
fun DispatcherLockLayer(onNext: () -> Unit) {
    val context = LocalContext.current
    var dName by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize().padding(24.dp)) {
        Text("2. 派單員白名單（可稍後補）", fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(
            "若派單員會換班，可以先略過。未設定時 APP 會先以監控群組作為邊界；設定後會改用白名單降低聊天誤判。",
            fontSize = 12.sp,
            color = Color.Gray
        )
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = dName,
            onValueChange = { dName = it },
            label = { Text("派單員顯示名稱（選填）") },
            supportingText = { Text("可填核心文字，不必輸入 emoji。") },
            modifier = Modifier.fillMaxWidth()
        )
        Button(onClick = { if(dName.isNotEmpty()) { OrderRepository.allowedDispatchers.add(dName.trim()); OrderRepository.saveSettings(context); dName="" } }, Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("鎖定派單員") }
        LazyColumn(Modifier.weight(1f).padding(top = 16.dp)) {
            items(OrderRepository.allowedDispatchers) { item ->
                ListItem(headlineContent = { Text(item, fontWeight = FontWeight.Bold) }, trailingContent = { IconButton(onClick = { OrderRepository.allowedDispatchers.remove(item); OrderRepository.saveSettings(context) }) { Icon(Icons.Default.Delete, null, tint = Color(0xFFE91E63)) } })
                HorizontalDivider(thickness = 0.5.dp)
            }
        }
        Button(onClick = onNext, Modifier.fillMaxWidth()) { Text("進入監控網格") }
    }
}

@SuppressLint("MissingPermission")
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MonitoringSettingsMenu(onOpenFailedRecords: () -> Unit) {
    val context = LocalContext.current
    val uriHandler = LocalUriHandler.current
    var expanded by remember { mutableStateOf(false) }
    var apiKeyDraft by remember { mutableStateOf(OrderRepository.googleMapsApiKey) }

    LaunchedEffect(expanded) {
        if (expanded) apiKeyDraft = OrderRepository.googleMapsApiKey
    }

    Box {
        IconButton(onClick = { expanded = true }) {
            Icon(Icons.Default.Settings, contentDescription = "設定", tint = Color(0xFF263238))
        }
        DropdownMenu(
            expanded = expanded,
            onDismissRequest = { expanded = false },
            modifier = Modifier.width(340.dp)
        ) {
            Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
                Text("設定", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Spacer(Modifier.height(8.dp))

                Text("介面顯示大小", fontSize = 12.sp, color = Color(0xFF546E7A))
                UiDisplaySize.values().forEach { size ->
                    val label = when (size) {
                        UiDisplaySize.COMPACT -> "緊湊"
                        UiDisplaySize.STANDARD -> "標準"
                        UiDisplaySize.LARGE -> "大字"
                    }
                    DropdownMenuItem(
                        text = { Text(label) },
                        trailingIcon = {
                            if (OrderRepository.uiDisplaySize == size) {
                                Icon(Icons.Default.Check, contentDescription = null, tint = Color(0xFF2E7D32))
                            }
                        },
                        onClick = {
                            OrderRepository.uiDisplaySize = size
                            OrderRepository.saveSettings(context)
                        }
                    )
                }

                HorizontalDivider(Modifier.padding(vertical = 6.dp), thickness = 0.5.dp)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("附近顯示預約單", fontWeight = FontWeight.SemiBold)
                        Text("關閉後只顯示 ETA 可抵達即時單", fontSize = 11.sp, color = Color.Gray)
                    }
                    Switch(
                        checked = OrderRepository.nearbyShowsReservationOrders,
                        onCheckedChange = {
                            OrderRepository.nearbyShowsReservationOrders = it
                            OrderRepository.saveSettings(context)
                        }
                    )
                }
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text("偵錯模式", fontWeight = FontWeight.SemiBold)
                        Text("開啟後不自動送出", fontSize = 11.sp, color = Color.Gray)
                    }
                    Switch(
                        checked = OrderRepository.isDebugMode,
                        onCheckedChange = {
                            OrderRepository.isDebugMode = it
                            OrderRepository.saveSettings(context)
                        }
                    )
                }

                HorizontalDivider(Modifier.padding(vertical = 8.dp), thickness = 0.5.dp)
                OutlinedTextField(
                    value = apiKeyDraft,
                    onValueChange = { apiKeyDraft = it },
                    label = { Text("Google Maps API Key") },
                    singleLine = true,
                    visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth()
                )
                Row(
                    Modifier.fillMaxWidth().padding(top = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "來源：${OrderRepository.serverMapsApiKeySource.ifBlank { if (OrderRepository.googleMapsApiKey.isBlank()) "未取得" else "本機" }}",
                        fontSize = 11.sp,
                        color = Color.Gray,
                        modifier = Modifier.weight(1f)
                    )
                    TextButton(onClick = {
                        OrderRepository.updateGoogleMapsApiKey(context, apiKeyDraft)
                    }) {
                        Text("儲存")
                    }
                }

                HorizontalDivider(Modifier.padding(vertical = 8.dp), thickness = 0.5.dp)
                Text("Token：${OrderRepository.authCode}", fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text("類型：${OrderRepository.tokenTypeLabel()}", fontSize = 12.sp)
                Text("到期：${OrderRepository.tokenExpiryLabel()}", fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(OrderRepository.authSummaryText(), fontSize = 11.sp, color = Color(0xFF546E7A), maxLines = 1, overflow = TextOverflow.Ellipsis)

                Row(
                    Modifier.fillMaxWidth().padding(top = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    TextButton(onClick = {
                        runCatching { uriHandler.openUri(SupportLink.url()) }
                    }) {
                        Text("升級 Premium")
                    }
                    TextButton(onClick = {
                        expanded = false
                        onOpenFailedRecords()
                    }) {
                        Text("報修紀錄")
                    }
                }
                Text(
                    text = "版本 ${OrderRepository.appVersionLabel()}",
                    fontSize = 10.sp,
                    color = Color.Gray,
                    modifier = Modifier.align(Alignment.End).padding(top = 4.dp)
                )
            }
        }
    }
}

@SuppressLint("MissingPermission")
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MonitoringLayer(onBack: () -> Unit, onOpenFailedRecords: () -> Unit) {
    val context = LocalContext.current
    val orders = OrderRepository.orders
    val taggedMentions = OrderRepository.taggedMentionMessages
    val displayMode = OrderRepository.orderDisplayMode
    val premiumEnabled = OrderRepository.isPremiumFeatureEnabled()
    val fusedLocationClient = remember { LocationServices.getFusedLocationProviderClient(context) }
    val visibleOrders = orders.filter { OrderRepository.matchesDisplayMode(it) }
    val groupedOrders = visibleOrders.groupBy { it.groupName }
    var etaFallback by remember { mutableStateOf(OrderRepository.READY_REPLY_TEXT) }

    // [新增] 捲動狀態與自動捲動邏輯
    val listState = rememberLazyListState()
    LaunchedEffect(visibleOrders.firstOrNull()?.id) {
        if (visibleOrders.isNotEmpty()) {
            listState.animateScrollToItem(0)
        }
    }

    LaunchedEffect(OrderRepository.isClientIdentityReady) {
        while (OrderRepository.isClientIdentityReady) {
            OrderRepository.refreshRuntimeOrderStatesIfStale()
            delay(15_000)
        }
    }

    LaunchedEffect(displayMode, premiumEnabled, orders.firstOrNull()?.id, orders.size) {
        val orderSnapshot = orders.toList()
        if (premiumEnabled && orderSnapshot.isNotEmpty()) {
            OrderRepository.refreshFatOrderCoordinates(orderSnapshot)
        }
        if (displayMode == OrderDisplayMode.H && orderSnapshot.isNotEmpty()) {
            OrderRepository.refreshHomecomingDropoffCoordinates(orderSnapshot)
        }
    }

    LaunchedEffect(displayMode, premiumEnabled, OrderRepository.nearbyShowsReservationOrders, orders.firstOrNull()?.id, orders.size) {
        while (displayMode == OrderDisplayMode.N && premiumEnabled && orders.isNotEmpty()) {
            val orderSnapshot = orders.toList()
            fusedLocationClient.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, null)
                .addOnSuccessListener { loc ->
                    if (loc != null) {
                        OrderRepository.refreshNearbyEtas(loc.latitude, loc.longitude, orderSnapshot)
                    } else {
                        OrderRepository.nearbyFilterStatus = "附近：無法取得手機定位"
                    }
                }
                .addOnFailureListener { err ->
                    OrderRepository.nearbyFilterStatus = "附近：定位失敗"
                    OrderRepository.sendLogToServer(WireLog.NEARBY_FILTER_ETA, "e1=${err.message?.take(120).orEmpty()}")
                }
            delay(60_000L)
        }
    }

    /*
    LaunchedEffect(displayMode, premiumEnabled, orders.firstOrNull()?.id, orders.size) {
        val orderSnapshot = orders.toList()
        if (premiumEnabled && orderSnapshot.isNotEmpty()) {
            OrderRepository.refreshFatOrderCoordinates(orderSnapshot)
        }
        if (displayMode == OrderDisplayMode.H && orderSnapshot.isNotEmpty()) {
            OrderRepository.refreshHomecomingDropoffCoordinates(orderSnapshot)
        } else if (displayMode == OrderDisplayMode.N && premiumEnabled && orderSnapshot.isNotEmpty()) {
            fusedLocationClient.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, null)
                .addOnSuccessListener { loc ->
                    if (loc != null) {
                        OrderRepository.refreshNearbyEtas(loc.latitude, loc.longitude, orderSnapshot)
                    } else {
                        OrderRepository.nearbyFilterStatus = "附近：無法取得手機定位"
                    }
                }
                .addOnFailureListener { err ->
                    OrderRepository.nearbyFilterStatus = "附近：定位失敗"
                    OrderRepository.sendLogToServer(WireLog.NEARBY_FILTER_ETA, "e1=${err.message?.take(120).orEmpty()}")
                }
        }
    }

    */

    Scaffold(
        topBar = {
            CenterAlignedTopAppBar(
                title = { Text("實時監控網格", fontWeight = FontWeight.Black) },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, null) } },
                actions = { 
                    MonitoringSettingsMenu(onOpenFailedRecords = onOpenFailedRecords)
                    IconButton(onClick = { OrderRepository.clear(context) }) { Icon(Icons.Default.Refresh, null, tint = Color(0xFF2196F3)) } 
                }
            )
        }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            MonitorBrandStrip(
                displayMode = displayMode,
                visibleCount = visibleOrders.size,
                totalCount = orders.size,
                premiumEnabled = premiumEnabled
            )
            Card(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp), colors = CardDefaults.cardColors(containerColor = Color(0xFFF5F5F5))) {
                Column(Modifier.padding(horizontal = 8.dp, vertical = 6.dp)) {
                    Text("接單模式", fontWeight = FontWeight.Bold, fontSize = 13.sp)
                    Row(
                        Modifier.fillMaxWidth().padding(top = 4.dp),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        FilterChip(
                            selected = displayMode == OrderDisplayMode.A,
                            onClick = {
                                OrderRepository.isMonitoringActive = true
                                OrderRepository.setOrderDisplayMode(context, OrderDisplayMode.A)
                            },
                            label = { Text("全部", maxLines = 1, fontSize = 12.sp) },
                            modifier = Modifier.weight(1f)
                        )
                        FilterChip(
                            selected = displayMode == OrderDisplayMode.H,
                            onClick = {
                                OrderRepository.isMonitoringActive = true
                                OrderRepository.setOrderDisplayMode(context, OrderDisplayMode.H)
                            },
                            label = { Text("歸巢", maxLines = 1, fontSize = 12.sp) },
                            modifier = Modifier.weight(1f)
                        )
                        FilterChip(
                            selected = displayMode == OrderDisplayMode.N,
                            enabled = premiumEnabled,
                            onClick = {
                                OrderRepository.isMonitoringActive = true
                                OrderRepository.setOrderDisplayMode(context, OrderDisplayMode.N)
                            },
                            label = { Text("附近", maxLines = 1, fontSize = 12.sp) },
                            modifier = Modifier.weight(1f)
                        )
                        FilterChip(
                            selected = displayMode == OrderDisplayMode.F,
                            enabled = premiumEnabled,
                            onClick = {
                                OrderRepository.isMonitoringActive = true
                                OrderRepository.setOrderDisplayMode(context, OrderDisplayMode.F)
                            },
                            label = { Text("肥單", maxLines = 1, fontSize = 12.sp) },
                            modifier = Modifier.weight(1f)
                        )
                    }
                    if (displayMode == OrderDisplayMode.H) {
                        OutlinedTextField(
                            value = OrderRepository.homecomingKeywords,
                            onValueChange = {
                                OrderRepository.homecomingKeywords = it
                                OrderRepository.saveSettings(context)
                            },
                            label = { Text("歸巢下車關鍵字") },
                            placeholder = { Text("例如：淡水、北投、士林") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth().padding(top = 6.dp)
                        )
                        Text(
                            text = "歸巢模式只顯示下車/備註符合關鍵字的訂單，已隱藏 ${orders.size - visibleOrders.size} 筆。",
                            fontSize = 11.sp,
                            color = Color(0xFF546E7A),
                            modifier = Modifier.padding(top = 4.dp)
                        )
                    }
                    if (!premiumEnabled) {
                        Text(
                            text = "進階功能未開啟：附近、肥單暫不可用。",
                            fontSize = 11.sp,
                            color = Color(0xFF757575),
                            modifier = Modifier.padding(top = 6.dp)
                        )
                    } else if (displayMode == OrderDisplayMode.N) {
                        Text(
                            text = "${OrderRepository.nearbyFilterStatus}；${if (OrderRepository.nearbyShowsReservationOrders) "含預約" else "不含預約"}；已隱藏 ${orders.size - visibleOrders.size} 筆。",
                            fontSize = 11.sp,
                            color = Color(0xFF546E7A),
                            modifier = Modifier.padding(top = 6.dp)
                        )
                    } else if (displayMode == OrderDisplayMode.F) {
                        Text(
                            text = "肥單模式只顯示預估高價值訂單；資料不足已隱藏 ${orders.size - visibleOrders.size} 筆。",
                            fontSize = 11.sp,
                            color = Color(0xFF546E7A),
                            modifier = Modifier.padding(top = 6.dp)
                        )
                    }
                    Row(
                        Modifier.fillMaxWidth().padding(top = 4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = OrderRepository.authSummaryText(),
                            fontSize = 11.sp,
                            color = if (OrderRepository.isAutomaticSendingAllowed()) Color(0xFF2E7D32) else Color(0xFFE65100),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f)
                        )
                        TextButton(
                            onClick = { OrderRepository.forceRefreshClientConfig(context) },
                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp)
                        ) {
                            Text("刷新", fontSize = 11.sp)
                        }
                    }
                }
            }

            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), Arrangement.SpaceEvenly) {
                listOf(OrderRepository.READY_REPLY_TEXT, "10", "15", "20").forEach { opt ->
                    FilterChip(selected = etaFallback == opt, onClick = { etaFallback = opt }, label = { Text(opt) })
                }
            }

            if (taggedMentions.isNotEmpty()) {
                TaggedMentionPanel(
                    messages = taggedMentions.take(3),
                    onClear = { OrderRepository.clearTaggedMentionMessages(context) }
                )
            }
            
            LazyColumn(
                state = listState, // [綁定] 捲動狀態
                modifier = Modifier.weight(1f).fillMaxWidth()
            ) {
                groupedOrders.forEach { (groupName, groupOrders) ->
                    item(key = "header_$groupName") {
                        Surface(Modifier.fillMaxWidth(), color = Color(0xFFEEEEEE)) {
                            Text(text = "🚩 $groupName", modifier = Modifier.padding(8.dp), fontSize = 12.sp, fontWeight = FontWeight.Bold)
                        }
                    }
                    items(groupOrders, key = { it.id }) { order ->
                        OrderCard(order, etaFallback, fusedLocationClient)
                    }
                }
                item { Spacer(Modifier.height(80.dp)) }
            }
        }
    }
}

@Composable
private fun TaggedMentionPanel(
    messages: List<TaggedMentionMessage>,
    onClear: () -> Unit
) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 4.dp),
        colors = CardDefaults.cardColors(containerColor = Color(0xFFE8F4FF))
    ) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("被標記訊息", fontWeight = FontWeight.Bold, fontSize = 13.sp)
                TextButton(
                    onClick = onClear,
                    contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp)
                ) {
                    Text("清除", fontSize = 11.sp)
                }
            }
            messages.forEach { item ->
                val timeText = if (item.timestamp > 0L) {
                    java.text.SimpleDateFormat("HH:mm", java.util.Locale.getDefault())
                        .format(java.util.Date(item.timestamp))
                } else {
                    ""
                }
                Text(
                    text = listOf(item.groupName, item.dispatcher, timeText)
                        .filter { it.isNotBlank() }
                        .joinToString(" / "),
                    fontSize = 10.sp,
                    color = Color(0xFF546E7A),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Text(
                    text = item.message,
                    fontSize = 13.sp,
                    color = Color(0xFF102A43),
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(bottom = 4.dp)
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FailedParsingLayer(onBack: () -> Unit) {
    val context = LocalContext.current
    val records = OrderRepository.failedParsings
    val clipboardManager = LocalClipboardManager.current
    
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("解析失敗原始紀錄", fontWeight = FontWeight.Bold) },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, null) } },
                actions = {
                    IconButton(onClick = { 
                        OrderRepository.failedParsings.clear() 
                        OrderRepository.saveSettings(context)
                    }) { Icon(Icons.Default.Delete, null) }
                }
            )
        }
    ) { padding ->
        LazyColumn(Modifier.fillMaxSize().padding(padding)) {
            items(records) { text ->
                Card(
                    Modifier.fillMaxWidth().padding(8.dp).clickable {
                        clipboardManager.setText(AnnotatedString(text))
                        Toast.makeText(context, "內容已複製", Toast.LENGTH_SHORT).show()
                    }
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(text = text, fontSize = 12.sp, color = Color.DarkGray)
                            Spacer(Modifier.height(4.dp))
                            Text("點擊複製原始內容", fontSize = 10.sp, color = Color.LightGray)
                        }
                        IconButton(onClick = {
                            OrderRepository.failedParsings.remove(text)
                            OrderRepository.saveSettings(context)
                        }) {
                            Icon(Icons.Default.Close, contentDescription = "刪除單筆", tint = Color.Gray)
                        }
                    }
                }
            }
            if (records.isEmpty()) {
                item {
                    Box(Modifier.fillParentMaxSize(), contentAlignment = Alignment.Center) {
                        Text("暫無失敗紀錄", color = Color.Gray)
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@SuppressLint("MissingPermission")
@Composable
fun OrderCard(order: CapturedOrder, etaFallback: String, fusedLocationClient: com.google.android.gms.location.FusedLocationProviderClient) {
    val context = LocalContext.current
    val cardColor = if (order.isTagMessage) Color(0xFFFFF9C4) else Color.White
    val fontDelta = OrderRepository.uiFontDeltaSp()
    val cardPadding = when (OrderRepository.uiDisplaySize) {
        UiDisplaySize.COMPACT -> 8.dp
        UiDisplaySize.STANDARD -> 12.dp
        UiDisplaySize.LARGE -> 14.dp
    }
    fun scaledSp(base: Int) = (base + fontDelta).coerceAtLeast(9).sp
    
    val isParsed = !order.isTagMessage && 
                   order.roadName != "地址解析中..." && 
                   order.roadName.isNotEmpty() && 
                   !order.roadName.contains("無指定")

    val isTruncatedOrder = !order.isTagMessage && order.isLikelyTruncated
    val serverAllowsAutomation = OrderRepository.isAutomaticSendingAllowed()
    val isRemoteHold = !order.isTagMessage && !serverAllowsAutomation
    val canAutoReply = order.canAutoReply && isParsed && !isTruncatedOrder && serverAllowsAutomation
    val isReviewOnly = !order.isTagMessage && !isTruncatedOrder && !canAutoReply && isParsed
    val isJumpOnly = !order.isTagMessage && (isTruncatedOrder || (!canAutoReply && !isParsed))
    val etaTarget = OrderRepository.buildEtaDestination(order)
    val runtimeState = OrderRepository.runtimeOrderStates[order.id]
    val nearbyEtaMinutes = OrderRepository.nearbyEtaMinutes(order)
    val fatOrderBadgeLabel = OrderRepository.fatOrderBadgeLabel(order)
    val fatOrderDetailText = OrderRepository.fatOrderDetailText(order)
    val isReservation = OrderRepository.isReservationOrder(order)
    val isNearbyEtaVisible = OrderRepository.isNearbyEtaWithinLimit(order)
    val isNearbyVisible = OrderRepository.isNearbyOrderVisible(order)
    val isNearbyReservationVisible = isNearbyVisible && isReservation
    val isFatVisible = fatOrderBadgeLabel != null
    val cardContainerColor = when {
        isJumpOnly || isReviewOnly -> Color(0xFFFFF3E0)
        isFatVisible -> Color(0xFFFFF8E1)
        isNearbyVisible -> Color(0xFFF1F8FF)
        order.isTagMessage -> Color(0xFFFFF9C4)
        else -> cardColor
    }
    val runtimeStateColor = when (runtimeState?.state) {
        "ACTIVE" -> Color(0xFF2E7D32)
        "CLAIM_ATTEMPTED" -> Color(0xFF1565C0)
        "ASSIGNED_OR_UNAVAILABLE" -> Color(0xFFE65100)
        "EXPIRED", "DISAPPEARED" -> Color(0xFF757575)
        "NEEDS_REVIEW" -> Color(0xFFD32F2F)
        else -> Color(0xFF546E7A)
    }

    Card(
        Modifier.padding(horizontal = 8.dp, vertical = 4.dp).fillMaxWidth()
            .combinedClickable(
                onClick = {
                    val clickHoldReason = when {
                        order.isTagMessage -> "tag_message"
                        isRemoteHold -> "remote_automation_disabled"
                        isJumpOnly && order.isLikelyTruncated -> "notification_truncated"
                        isJumpOnly -> "jump_only_unparsed"
                        !canAutoReply -> order.parserFailureReason ?: "manual_review"
                        else -> "none"
                    }
                    OrderRepository.recordUserClicked(order, etaFallback, clickHoldReason)
                    if (order.isTagMessage) {
                        OrderRepository.activeMentionOnly = false
                        A2.isProcessingTag = true
                        A2.isTaskPending = true
                        A2.currentProcessingOrderId = order.id
                    } else {
                        if (!OrderRepository.isAutomaticSendingAllowed()) {
                            Toast.makeText(context, "${OrderRepository.automationHoldReason()}：僅開啟 LINE", Toast.LENGTH_SHORT).show()
                            OrderRepository.clearActive()
                            OrderRepository.recordAttemptSendResult(order.id, "remote_hold_jump", "remote_automation_disabled")
                            A2.isProcessingTag = false
                            A2.isTaskPending = false
                        } else if (isJumpOnly) {
                            val toastText = if (order.isLikelyTruncated) {
                                "疑似截斷：跳轉後只標記，不貼路名/ETA"
                            } else {
                                "解析不完整：跳轉後只標記，不貼路名/ETA"
                            }
                            Toast.makeText(context, toastText, Toast.LENGTH_SHORT).show()
                            OrderRepository.currentTrackingMode = TrackingMode.CLICKED
                            OrderRepository.activeGroupName = order.groupName
                            OrderRepository.activeDispatcher = order.dispatcher
                            OrderRepository.activeRoadName = ""
                            OrderRepository.beginEtaDecision(order.id, "", readyImmediately = true)
                            OrderRepository.activeHoldForReview = true
                            OrderRepository.activeMentionOnly = true
                            OrderRepository.activeMentionVerified = false
                            A2.isProcessingTag = false
                            A2.isTaskPending = true
                            A2.currentProcessingOrderId = order.id
                        } else {
                            OrderRepository.currentTrackingMode = TrackingMode.CLICKED
                            OrderRepository.activeGroupName = order.groupName
                            OrderRepository.activeDispatcher = order.dispatcher
                            val claimPayloadBase = OrderRepository.buildClaimPayloadBase(order)
                            val shouldRequestEta = OrderRepository.shouldRequestEtaForClaim(order, etaFallback)
                            OrderRepository.activeRoadName = claimPayloadBase
                            OrderRepository.beginEtaDecision(
                                orderId = order.id,
                                fallback = etaFallback,
                                readyImmediately = !shouldRequestEta
                            )
                            OrderRepository.activeHoldForReview = !canAutoReply
                            OrderRepository.activeMentionOnly = false
                            OrderRepository.activeMentionVerified = OrderRepository.isNoMentionGroup(order.groupName)
                            A2.isProcessingTag = false
                            
                            if (shouldRequestEta) {
                                fusedLocationClient.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, null)
                                    .addOnSuccessListener { loc ->
                                        if (loc != null) {
                                            CoroutineScope(Dispatchers.IO).launch {
                                                val mins = OrderRepository.getEstimatedMinutes(loc.latitude, loc.longitude, etaTarget)
                                                if (mins >= 0) {
                                                    OrderRepository.completeEtaSuccess(
                                                        order.id,
                                                        OrderRepository.decideClaimEtaText(order, etaFallback, mins)
                                                    )
                                                } else {
                                                    OrderRepository.completeEtaFailure(order.id, "api_failed")
                                                }
                                            }
                                        } else {
                                            OrderRepository.sendLogToServer(WireLog.ETA_FAIL, "current_location_null; fallback=$etaFallback; dest=$etaTarget")
                                            OrderRepository.completeEtaFailure(order.id, "current_location_null")
                                        }
                                    }
                                    .addOnFailureListener { err ->
                                        OrderRepository.sendLogToServer(WireLog.ETA_FAIL, "e1=${err.message}; fb=$etaFallback; d=$etaTarget")
                                        OrderRepository.completeEtaFailure(order.id, "e1")
                                    }
                            }
                            A2.isTaskPending = true
                            A2.currentProcessingOrderId = order.id
                        }
                    }
                    
                    val options = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                        ActivityOptions.makeBasic().setPendingIntentBackgroundActivityStartMode(ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED).toBundle()
                    } else null
                    val jumpRequestedAt = System.currentTimeMillis()
                    A2.lastJumpRequestedAtMs = jumpRequestedAt
                    OrderRepository.sendLogToServer(
                        WireLog.LINE_JUMP_REQUESTED,
                        listOf(
                            "order_id=${order.id.take(80)}",
                            "group=${order.groupName.replace(Regex("\\s+"), " ").take(80)}",
                            "dispatcher=${order.dispatcher.replace(Regex("\\s+"), " ").take(80)}",
                            "has_pending_intent=${order.pendingIntent != null}",
                            "fallback=${etaFallback.take(20)}",
                            "can_auto_reply=$canAutoReply",
                            "hold_reason=$clickHoldReason",
                            "timestamp_ms=$jumpRequestedAt"
                        ).joinToString("; ")
                    )
                    try { order.pendingIntent?.send(context, 0, null, null, null, null, options) } 
                    catch (e: Exception) { 
                        OrderRepository.sendLogToServer(
                            WireLog.LINE_JUMP_FALLBACK_LAUNCH,
                            "order_id=${order.id.take(80)}; error=${e.javaClass.simpleName}:${e.message?.take(120).orEmpty()}"
                        )
                        val intent = context.packageManager.getLaunchIntentForPackage("jp.naver.line.android")
                        context.startActivity(intent, options)
                    }
                },
                onLongClick = {
                    val unicodeInfo = OrderRepository.extractEmojiUnicodes(order.fullContent)
                    val debugPacket = "【手動報修】\n內容: ${order.fullContent}\n發現符號: $unicodeInfo\n解析上車: ${order.roadName}\n解析下車: ${order.destination}\n來源: ${order.groupName}"
                    OrderRepository.addFailedParsing(context, debugPacket)
                    OrderRepository.sendLogToServer(WireLog.MANUAL_REPORT, debugPacket)
                    Toast.makeText(context, "已紀錄並回傳錯誤，感謝回報！", Toast.LENGTH_SHORT).show()
                }
            ),
        colors = CardDefaults.cardColors(containerColor = cardContainerColor),
        elevation = CardDefaults.cardElevation(defaultElevation = 3.dp)
    ) {
        Column(Modifier.padding(cardPadding)) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 7.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                OrderBadge(
                    text = if (isReservation) "預約" else "即時",
                    background = if (isReservation) Color(0xFF5E35B1) else Color(0xFF263238)
                )
                if (isNearbyVisible) {
                    OrderBadge(
                        text = if (isReservation) "附近 預約" else "附近 ${nearbyEtaMinutes}分",
                        background = Color(0xFF0288D1)
                    )
                }
                if (isFatVisible) {
                    OrderBadge(
                        text = fatOrderBadgeLabel.orEmpty(),
                        background = Color(0xFFFFD21F),
                        foreground = Color(0xFF111820)
                    )
                }
                if (BuildConfig.DEBUG) runtimeState?.let { state ->
                    val stateLabel = when (state.state) {
                        "ACTIVE" -> "有效"
                        "CLAIM_ATTEMPTED" -> "已搶"
                        "ASSIGNED_OR_UNAVAILABLE" -> "已派"
                        "EXPIRED" -> "過期"
                        "DISAPPEARED" -> "消失"
                        "NEEDS_REVIEW" -> "複核"
                        else -> state.state.take(8)
                    }
                    OrderBadge(text = stateLabel, background = runtimeStateColor)
                }
            }

            if (isRemoteHold) {
                Text(
                    text = "${OrderRepository.automationHoldReason()}・僅開啟 LINE",
                    fontSize = scaledSp(12),
                    color = Color(0xFFE65100),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 2.dp)
                )
            } else if (isReviewOnly) {
                Text(
                    text = "解析風險・預填不送出",
                    fontSize = scaledSp(12),
                    color = Color(0xFFE65100),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 2.dp)
                )
            } else if (isJumpOnly) {
                Text(
                    text = if (order.isLikelyTruncated) "疑似截斷・跳轉只標記" else "解析不完整・跳轉只標記",
                    fontSize = scaledSp(12),
                    color = Color(0xFFE65100),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 2.dp)
                )
            }

            if (BuildConfig.DEBUG) runtimeState?.let { state ->
                val reason = state.stateReason.takeIf { it.isNotBlank() }?.let { " / $it" }.orEmpty()
                Text(
                    text = "Run" + "time: ${state.state}$reason",
                    fontSize = scaledSp(11),
                    color = runtimeStateColor,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(bottom = 3.dp)
                )
            }

            if (isNearbyEtaVisible) {
                Text(
                    text = "附近: ETA ${nearbyEtaMinutes}分內",
                    fontSize = scaledSp(12),
                    color = Color(0xFF1565C0),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 3.dp)
                )
            } else if (isNearbyReservationVisible) {
                Text(
                    text = "附近: 預約單",
                    fontSize = scaledSp(12),
                    color = Color(0xFF1565C0),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 3.dp)
                )
            }

            if (fatOrderDetailText != null) {
                Text(
                    text = fatOrderDetailText,
                    fontSize = scaledSp(12),
                    color = Color(0xFFE65100),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 3.dp)
                )
            }

            if (order.orderTime.isNotEmpty()) {
                Text(
                    text = "時間: ${order.orderTime}",
                    fontSize = scaledSp(17),
                    color = Color(0xFF1565C0),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 4.dp)
                )
            }

            Text(
                text = if (isParsed) "上車: ${order.roadName}" else "上車: 無法解析",
                fontSize = scaledSp(16),
                color = Color.Black,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.padding(bottom = 2.dp)
            )

            if (order.destination.isNotEmpty()) {
                Text(
                    text = "下車: ${order.destination}",
                    fontSize = scaledSp(15),
                    color = Color.Red,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(bottom = 2.dp)
                )
            }
            
            if (order.remarks.isNotEmpty()) {
                Text(
                    text = "備註: ${order.remarks}",
                    fontSize = scaledSp(15),
                    color = Color(0xFFE65100),
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 4.dp)
                )
            }

            Spacer(Modifier.height(6.dp))
            if (isJumpOnly) {
                Text(
                    text = "原文:\n${order.fullContent}",
                    fontSize = scaledSp(12),
                    color = Color(0xFF616161),
                    maxLines = 5,
                    overflow = TextOverflow.Ellipsis
                )
            } else {
                Text(
                    text = order.fullContent.replace("\n", " "), 
                    fontSize = scaledSp(11), 
                    color = Color.LightGray, 
                    maxLines = 1, 
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
    }
}

fun isNotificationServiceEnabled(context: Context) = NotificationManagerCompat.getEnabledListenerPackages(context).contains(context.packageName)
fun isAccessibilityServiceEnabled(context: Context): Boolean {
    val expected = ComponentName(context, A2::class.java)
    val enabledServices = Settings.Secure.getString(
        context.contentResolver,
        Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
    ).orEmpty()

    return enabledServices
        .split(':')
        .mapNotNull { ComponentName.unflattenFromString(it) }
        .any { it.packageName == expected.packageName && it.className == expected.className }
}
