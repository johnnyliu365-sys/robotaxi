package com.example.myapplication

import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Base64

class OrderParserReplayTest {
    @Test
    fun replayPendingParserCasesAndWriteReport() {
        val root = findProjectRoot()
        val input = File(root, "docs/parser_replay_input.tsv")
        assertTrue("Missing parser_replay_input.tsv. Run tools/export_parser_replay_input.py first.", input.exists())
        val rows = mutableListOf<ReplayRow>()

        input.readLines(Charsets.UTF_8).drop(1).filter { it.isNotBlank() }.forEach { line ->
            val cols = line.split("\t")
            if (cols.size < 5) return@forEach
            val sourceLogId = cols[0]
            val tag = cols[1]
            val timestampValue = cols[2]
            val group = decode(cols[3])
            val raw = decode(cols[4])
            val parsed = OrderParser.parseNotificationMessage(raw, group)
            val successes = parsed.filter { it.isSuccess }
            val first = parsed.firstOrNull()
            val status = when {
                successes.isNotEmpty() -> "success"
                parsed.isEmpty() -> "ignored"
                else -> "failed"
            }

            rows += ReplayRow(
                sourceLogId = sourceLogId,
                tag = tag,
                timestamp = timestampValue,
                groupName = group,
                rawText = raw,
                status = status,
                pickup = successes.firstOrNull()?.pickup ?: first?.pickup.orEmpty(),
                destination = successes.firstOrNull()?.destination ?: first?.destination.orEmpty(),
                failureReason = first?.failureReason.orEmpty(),
                matchedRules = (successes.firstOrNull() ?: first)?.matchedRules.orEmpty().joinToString(",")
            )
        }

        val total = rows.size
        val success = rows.count { it.status == "success" }
        val failed = rows.count { it.status == "failed" }
        val ignored = rows.count { it.status == "ignored" }
        val timestamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd_HHmmss"))
        val docs = File(root, "docs")
        docs.mkdirs()

        val report = buildString {
            appendLine("# Parser Replay Report")
            appendLine()
            appendLine("Generated: `$timestamp`")
            appendLine("Input: `docs/parser_cases_pending.json`")
            appendLine()
            appendLine("## Summary")
            appendLine()
            appendLine("| Metric | Count |")
            appendLine("|---|---:|")
            appendLine("| Total cases | $total |")
            appendLine("| Success | $success |")
            appendLine("| Failed | $failed |")
            appendLine("| Ignored / non-order | $ignored |")
            appendLine("| Not successful | ${failed + ignored} |")
            appendLine()
            appendLine("## Failed Cases")
            appendLine()
            rows.filter { it.status == "failed" }.take(80).forEach { row ->
                appendLine("### #${row.sourceLogId} ${row.timestamp} ${row.tag}")
                appendLine()
                appendLine("- Group: `${row.groupName}`")
                appendLine("- Failure: `${row.failureReason.ifBlank { "unknown" }}`")
                appendLine("- Parsed pickup: `${row.pickup}`")
                appendLine("- Parsed destination: `${row.destination}`")
                appendLine("- Rules: `${row.matchedRules}`")
                appendLine()
                appendLine("```text")
                appendLine(row.rawText)
                appendLine("```")
                appendLine()
            }
            appendLine("## Ignored / Non-Order Samples")
            appendLine()
            rows.filter { it.status == "ignored" }.take(40).forEach { row ->
                appendLine("### #${row.sourceLogId} ${row.timestamp} ${row.tag}")
                appendLine()
                appendLine("- Group: `${row.groupName}`")
                appendLine()
                appendLine("```text")
                appendLine(row.rawText)
                appendLine("```")
                appendLine()
            }
        }

        val markdownReport = File(docs, "parser_replay_report_$timestamp.md")
        markdownReport.writeText(report, Charsets.UTF_8)
        File(docs, "parser_replay_latest.md").writeText(report, Charsets.UTF_8)

        val json = buildString {
            appendLine("{")
            appendLine("  \"generated_at\": \"$timestamp\",")
            appendLine("  \"total\": $total,")
            appendLine("  \"success\": $success,")
            appendLine("  \"failed\": $failed,")
            appendLine("  \"ignored\": $ignored,")
            appendLine("  \"not_successful\": ${failed + ignored}")
            appendLine("}")
        }
        File(docs, "parser_replay_latest.json").writeText(json, Charsets.UTF_8)

        println("Parser replay report: ${markdownReport.absolutePath}")
        println("Parser replay summary: total=$total success=$success failed=$failed ignored=$ignored")
    }

    private fun decode(value: String): String {
        return String(Base64.getDecoder().decode(value), Charsets.UTF_8)
    }

    private fun findProjectRoot(): File {
        var dir = File(System.getProperty("user.dir")).absoluteFile
        repeat(6) {
            if (File(dir, "docs/parser_cases_pending.json").exists()) return dir
            dir = dir.parentFile ?: return File(System.getProperty("user.dir")).absoluteFile
        }
        return File(System.getProperty("user.dir")).absoluteFile
    }

    private data class ReplayRow(
        val sourceLogId: String,
        val tag: String,
        val timestamp: String,
        val groupName: String,
        val rawText: String,
        val status: String,
        val pickup: String,
        val destination: String,
        val failureReason: String,
        val matchedRules: String
    )
}
