package com.robotaxi.eventsourcing

/**
 * Interface for Replay logic.
 * Responsible for preparing a deterministic event stream for state reconstruction.
 */
interface ReplayEngine {
    /**
     * Takes a list of raw events and returns a sorted, deterministic stream.
     * Guaranteed to produce the same order for the same set of events.
     */
    fun prepareStream(events: List<RawLineEvent>): List<RawLineEvent>
}

/**
 * Standard implementation of [ReplayEngine].
 * Ensures determinism by sorting primarily by [RawLineEvent.receivedAtMs],
 * then by [RawLineEvent.ingestSequence], and finally by [RawLineEvent.eventId].
 */
class DefaultReplayEngine : ReplayEngine {
    override fun prepareStream(events: List<RawLineEvent>): List<RawLineEvent> {
        return events.sortedWith(
            compareBy<RawLineEvent> { it.receivedAtMs }
                .thenBy { it.ingestSequence ?: 0L }
                .thenBy { it.eventId }
        )
    }
}
