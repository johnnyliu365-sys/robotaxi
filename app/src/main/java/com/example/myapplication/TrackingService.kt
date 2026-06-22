package com.example.myapplication

import android.Manifest
import android.annotation.SuppressLint
import android.app.*
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.Location
import android.os.Build
import android.os.IBinder
import android.os.Looper
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.google.android.gms.location.*
import kotlinx.coroutines.*
import kotlin.math.abs
import kotlin.math.sqrt

class TrackingService : Service(), SensorEventListener {

    private lateinit var fusedLocationClient: FusedLocationProviderClient
    private lateinit var sensorManager: SensorManager
    private var gyroscope: Sensor? = null
    private var accelerometer: Sensor? = null
    
    private val serviceScope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private var movementMonitorJob: Job? = null
    
    private var lastMovementTime = 0L
    private var lastHighFreqTriggerTime = 0L

    // [感測器數據存儲]
    private var lastAccValues = FloatArray(3)
    private var lastGyroValues = FloatArray(3)
    private var lastAccuracy = 0f

    // [感測器融合優化]
    private var gravityValues = FloatArray(3)
    private var filteredGyro = FloatArray(3)
    private val alpha = 0.15f 
    
    private var currentWorldZRotation = 0f
    private var currentTotalGyroMag = 0f

    // [流式監聽組件]
    private var lastLocationSentTime = 0L
    private val locationCallback = object : LocationCallback() {
        override fun onLocationResult(locationResult: LocationResult) {
            val location = locationResult.lastLocation ?: return
            handleNewLocation(location)
        }
    }

    private fun remoteLog(msg: String) {
        Log.d("TRACKING_LOG", msg)
        OrderRepository.sendLogToServer("TRACKING_LOG", msg)
    }

    private fun hasLocationPermission(): Boolean {
        return ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
    }

    override fun onCreate() {
        super.onCreate()
        OrderRepository.loadFromDisk(applicationContext)
        if (!hasLocationPermission()) {
            Log.d("TRACKING_LOG", "TrackingService: location permission missing, stop upload")
            stopSelf()
            return
        }
        remoteLog("TrackingService: started, sensor/location upload active")
        
        fusedLocationClient = LocationServices.getFusedLocationProviderClient(this)
        sensorManager = getSystemService(Context.SENSOR_SERVICE) as SensorManager
        
        gyroscope = sensorManager.getDefaultSensor(Sensor.TYPE_GYROSCOPE)
        accelerometer = sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
        
        startForeground(1, createNotification())
        applyLocationRequest() // 啟動流式監聽
        
        gyroscope?.let { sensorManager.registerListener(this, it, SensorManager.SENSOR_DELAY_UI) }
        accelerometer?.let { sensorManager.registerListener(this, it, SensorManager.SENSOR_DELAY_UI) }
    }

    /**
     * 核心修正：根據當前模式動態調整系統級流式監聽參數
     */
    @SuppressLint("MissingPermission")
    private fun applyLocationRequest() {
        val mode = OrderRepository.currentTrackingMode
        
        // 設定更新頻率 (毫秒)
        val interval = when (mode) {
            TrackingMode.MOVING -> 1000L      // 運動中基本頻率 1Hz
            TrackingMode.CLICKED -> 30000L    
            TrackingMode.STATIONARY -> 180000L 
        }
        
        // [修正] 轉彎時系統底層允許的最快更新頻率
        val fastestInterval = if (mode == TrackingMode.MOVING) 200L else 5000L

        remoteLog("更新監聽配置: Mode=$mode, Interval=${interval}ms, Fastest=${fastestInterval}ms")

        val locationRequest = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, interval)
            .setMinUpdateIntervalMillis(fastestInterval)
            .setWaitForAccurateLocation(false)
            .build()

        fusedLocationClient.removeLocationUpdates(locationCallback)
        fusedLocationClient.requestLocationUpdates(locationRequest, locationCallback, Looper.getMainLooper())
    }

    private fun handleNewLocation(location: Location) {
        lastAccuracy = location.accuracy
        if (location.accuracy > 50f) return

        // 檢查是否需要節流 (Throttling)
        val now = System.currentTimeMillis()
        val isTurning = (now - lastHighFreqTriggerTime) < 2000
        val minInterval = if (isTurning) 150L else 900L
        
        if (now - lastLocationSentTime < minInterval) return
        lastLocationSentTime = now

        // 傳送 12 維數據 (包含實測座標與客戶端精確時間)
        OrderRepository.sendLocationToServer(
            lat = location.latitude, 
            lng = location.longitude, 
            mode = OrderRepository.currentTrackingMode,
            accuracy = lastAccuracy,
            accX = lastAccValues[0],
            accY = lastAccValues[1],
            accZ = lastAccValues[2],
            gyroX = lastGyroValues[0],
            gyroY = lastGyroValues[1],
            gyroZ = lastGyroValues[2],
            yaw = currentWorldZRotation,
            gyroMag = currentTotalGyroMag,
            clientTsMs = location.time,
            locationElapsedRealtimeNanos = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.JELLY_BEAN_MR1) {
                location.elapsedRealtimeNanos
            } else {
                0L
            },
            locationSpeedMps = if (location.hasSpeed()) location.speed else 0f,
            locationBearing = if (location.hasBearing()) location.bearing else 0f,
            locationProvider = location.provider ?: ""
        )
    }

    override fun onSensorChanged(event: SensorEvent?) {
        if (event == null) return

        when (event.sensor.type) {
            Sensor.TYPE_ACCELEROMETER -> {
                lastAccValues = event.values.clone()
                gravityValues[0] = alpha * event.values[0] + (1 - alpha) * gravityValues[0]
                gravityValues[1] = alpha * event.values[1] + (1 - alpha) * gravityValues[1]
                gravityValues[2] = alpha * event.values[2] + (1 - alpha) * gravityValues[2]
            }
            Sensor.TYPE_GYROSCOPE -> {
                lastGyroValues = event.values.clone()
                filteredGyro[0] = alpha * event.values[0] + (1 - alpha) * filteredGyro[0]
                filteredGyro[1] = alpha * event.values[1] + (1 - alpha) * filteredGyro[1]
                filteredGyro[2] = alpha * event.values[2] + (1 - alpha) * filteredGyro[2]

                val gravityMag = sqrt(gravityValues[0]*gravityValues[0] + gravityValues[1]*gravityValues[1] + gravityValues[2]*gravityValues[2])
                
                if (gravityMag > 0.1f) {
                    currentWorldZRotation = abs(
                        (filteredGyro[0] * gravityValues[0] + 
                         filteredGyro[1] * gravityValues[1] + 
                         filteredGyro[2] * gravityValues[2]) / gravityMag
                    )
                    currentTotalGyroMag = sqrt(filteredGyro[0]*filteredGyro[0] + filteredGyro[1]*filteredGyro[1] + filteredGyro[2]*filteredGyro[2])
                    
                    // 偵測轉彎 (Yaw Rate > 0.3)
                    if (currentWorldZRotation > 0.3f) {
                        lastHighFreqTriggerTime = System.currentTimeMillis()
                    }

                    if (currentWorldZRotation > 0.5f || currentTotalGyroMag > 0.6f) {
                        lastMovementTime = System.currentTimeMillis()
                        
                        if (OrderRepository.currentTrackingMode != TrackingMode.MOVING) {
                            remoteLog("偵測到運動 (Yaw: $currentWorldZRotation) -> 提升監聽頻率")
                            OrderRepository.currentTrackingMode = TrackingMode.MOVING
                            applyLocationRequest() // 切換至運動模式的高頻監聽
                            startMovementTimeoutMonitor()
                        }
                    }
                }
            }
        }
    }

    private fun startMovementTimeoutMonitor() {
        movementMonitorJob?.cancel()
        movementMonitorJob = serviceScope.launch {
            while (isActive) {
                delay(1000)
                val idleDuration = System.currentTimeMillis() - lastMovementTime
                
                if (idleDuration > 5000) {
                    if (currentWorldZRotation < 0.15f && currentTotalGyroMag < 0.2f) {
                        if (OrderRepository.currentTrackingMode == TrackingMode.MOVING) {
                            remoteLog("確認靜止 -> 降級監聽頻率")
                            OrderRepository.currentTrackingMode = TrackingMode.STATIONARY
                            applyLocationRequest()
                        }
                        break
                    } else if (idleDuration > 15000) {
                        remoteLog("長時間無運動變化 -> 強制降級監聽頻率")
                        OrderRepository.currentTrackingMode = TrackingMode.STATIONARY
                        applyLocationRequest()
                        break
                    }
                }
            }
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}

    private fun createNotification(): Notification {
        val channelId = "tracking_channel"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(channelId, "位置追蹤服務", NotificationManager.IMPORTANCE_LOW)
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(channel)
        }
        val launchIntent = packageManager.getLaunchIntentForPackage(packageName)
            ?: Intent(this, MainActivity::class.java)
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
        )
        return NotificationCompat.Builder(this, channelId)
            .setContentTitle("司機助手 軌跡採集中")
            .setContentText("流式平滑更新模式已啟用")
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentIntent(pendingIntent)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!hasLocationPermission()) {
            stopSelf()
            return START_NOT_STICKY
        }
        return START_NOT_STICKY
    }
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onTaskRemoved(rootIntent: Intent?) {
        remoteLog("TrackingService: app task removed, stop sensor/location upload")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } else {
            @Suppress("DEPRECATION")
            stopForeground(true)
        }
        stopSelf()
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        super.onDestroy()
        remoteLog("TrackingService: destroyed, stop sensor/location upload")
        OrderRepository.currentTrackingMode = TrackingMode.STATIONARY
        serviceScope.cancel()
        if (::sensorManager.isInitialized) sensorManager.unregisterListener(this)
        if (::fusedLocationClient.isInitialized) fusedLocationClient.removeLocationUpdates(locationCallback)
    }
}
