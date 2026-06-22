package com.robotaxi.eventsourcing

import java.util.concurrent.ConcurrentLinkedQueue

/**
 * Interface for Audit Trail storage.
 * Responsible only for recording and retrieving audit entries.
 */
interface AuditRepository {
    fun record(entry: AuditEntry)
    fun findByEventId(eventId: String): List<AuditEntry>
    fun findByOrderId(orderId: String): List<AuditEntry>
    fun findAll(): List<AuditEntry>
}

/**
 * Thread-safe in-memory implementation of [AuditRepository].
 * Strictly append-only for audit records.
 */
class InMemoryAuditRepository : AuditRepository {
    
    private val entries = ConcurrentLinkedQueue<AuditEntry>()

    override fun record(entry: AuditEntry) {
        entries.add(entry)
    }

    override fun findByEventId(eventId: String): List<AuditEntry> {
        return entries.filter { it.sourceEventId == eventId }
    }

    override fun findByOrderId(orderId: String): List<AuditEntry> {
        return entries.filter { it.orderId == orderId }
    }

    override fun findAll(): List<AuditEntry> {
        return entries.toList()
    }
}
