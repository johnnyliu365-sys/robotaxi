package com.robotaxi.eventsourcing

import java.util.concurrent.ConcurrentLinkedQueue

/**
 * A thread-safe, append-only in-memory implementation of [EventStore].
 * Strictly follows Event Sourcing principles:
 * - Append-only: No update or delete operations.
 * - Immutable: Stores the immutable [RawLineEvent].
 * - Queryable: Supports filtering by groupId and timestamp.
 */
class InMemoryEventStore : EventStore {
    
    // ConcurrentLinkedQueue ensures thread-safe appends and lock-free iteration
    private val storage = ConcurrentLinkedQueue<RawLineEvent>()

    /**
     * Appends a new event to the store.
     * @return The eventId of the appended event.
     */
    override fun append(event: RawLineEvent): String {
        storage.add(event)
        return event.eventId
    }

    /**
     * Loads events for a specific group, optionally since a certain timestamp.
     * Returns a new list to preserve the internal state's integrity.
     */
    override fun loadGroupEvents(groupId: String, sinceMs: Long?): List<RawLineEvent> {
        return storage.asSequence()
            .filter { it.groupId == groupId }
            .filter { sinceMs == null || it.receivedAtMs >= sinceMs }
            .sortedWith(
                compareBy<RawLineEvent> { it.receivedAtMs }
                    .thenBy { it.ingestSequence ?: 0L }
                    .thenBy { it.eventId }
            )
            .toList()
    }
}
