package com.stargrad.voice.audio

import android.util.Log
import com.stargrad.voice.storage.RecordingFileName
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.channels.FileChannel
import java.nio.charset.StandardCharsets
import java.util.Locale

/** Embeds capture identity in the M4A container as QuickTime/Apple-style metadata. */
internal object Mp4MetadataWriter {
    private const val TAG = "Mp4MetadataWriter"
    private const val DOMAIN = "com.stargrad.voice"
    private const val SCHEMA = "stargrad.voice.segment.v3"
    data class CaptureMetadata(val deviceIdPostfix: String, val recordingStartedAt: String, val recordingStartedAtUnix: String, val recordingSequence: String) {
        fun json(): String =
            "{\"schema\":\"$SCHEMA\",\"device_id_postfix\":\"$deviceIdPostfix\",\"recording_started_at\":\"$recordingStartedAt\",\"recording_started_at_unix\":\"$recordingStartedAtUnix\",\"recording_sequence\":\"$recordingSequence\"}"
    }

    fun metadataFromFileName(fileName: String): CaptureMetadata? {
        val mid = RecordingFileName.field(fileName, "mid", "[A-Za-z0-9]{6}") ?: return null
        val tm = RecordingFileName.field(fileName, "tm", "\\d{8}T\\d{6}[+-]\\d{4}") ?: return null
        val utc = RecordingFileName.field(fileName, "utc", "\\d{10}") ?: return null
        val seq = RecordingFileName.field(fileName, "seq", "\\d{8}") ?: return null
        return CaptureMetadata(mid.uppercase(Locale.US), tm, utc, seq)
    }

    /** Returns true only when embedded metadata is present in the finalized M4A. */
    fun write(file: File, canonicalFileName: String = file.name): Boolean {
        val metadata = metadataFromFileName(canonicalFileName)
        if (metadata == null) {
            Log.e(TAG, "Filename did not match canonical metadata pattern: [" + canonicalFileName + "]")
            return false
        }
        require(file.isFile && file.length() > 0L) { "M4A file is missing or empty" }
        val parent = file.parentFile ?: error("M4A file has no parent directory")
        val temp = File(parent, file.name + ".metadata.tmp")
        val backup = File(parent, file.name + ".metadata.bak")
        try {
            RandomAccessFile(file, "r").use { input ->
                val channel = input.channel
                val fileSize = channel.size()
                val boxes = topLevelBoxes(channel, fileSize)
                val moov = boxes.firstOrNull { it.type == "moov" }
                    ?: error("M4A has no moov atom")
                require(moov.headerSize == 8L && moov.size <= MAX_MOOV_BYTES) {
                    "Unsupported moov atom header/size"
                }
                val mediaBoxes = boxes.filter { it.type == "mdat" }
                require(mediaBoxes.isNotEmpty()) { "M4A has no mdat atom" }
                val mediaBeforeMoov = mediaBoxes.all { it.offset < moov.offset }
                val mediaAfterMoov = mediaBoxes.all { it.offset > moov.offset }
                require(mediaBeforeMoov || mediaAfterMoov) {
                    "Unsupported interleaved moov/mdat layout"
                }

                val moovBytes = ByteArray(moov.size.toInt())
                channel.position(moov.offset)
                readFully(channel, ByteBuffer.wrap(moovBytes))
                if (containsDomain(moovBytes)) return true
                require(!hasChildAtom(moovBytes, "udta")) {
                    "Existing udta metadata found; refusing to overwrite unknown metadata"
                }

                val udta = buildUdta(metadata)
                val newMoovSize = moovBytes.size.toLong() + udta.size
                require(newMoovSize <= 0xFFFF_FFFFL) { "moov atom is too large" }
                ByteBuffer.wrap(moovBytes).order(ByteOrder.BIG_ENDIAN).putInt(newMoovSize.toInt())

                val freeBeforeMedia = if (mediaAfterMoov) {
                    val free = boxes.firstOrNull { it.offset == moov.offset + moov.size }
                        ?: error("moov-before-mdat layout has no adjacent free atom")
                    require(free.type == "free" && free.offset + free.size <= mediaBoxes.minOf { it.offset }) {
                        "Expected a free atom between moov and mdat"
                    }
                    val reducedFreeSize = free.size - udta.size
                    require(reducedFreeSize >= 8L) {
                        "Free atom is too small for safe in-place metadata insertion"
                    }
                    free to reducedFreeSize
                } else {
                    null
                }

                FileOutputStream(temp).use { output ->
                    val out = output.channel
                    copyRange(channel, out, 0L, moov.offset)
                    writeFully(out, ByteBuffer.wrap(moovBytes))
                    writeFully(out, ByteBuffer.wrap(udta))
                    if (freeBeforeMedia != null) {
                        val (free, reducedFreeSize) = freeBeforeMedia
                        val freeHeader = ByteBuffer.allocate(8).order(ByteOrder.BIG_ENDIAN)
                            .putInt(reducedFreeSize.toInt())
                            .put("free".toByteArray(StandardCharsets.ISO_8859_1))
                        freeHeader.flip()
                        writeFully(out, freeHeader)
                        // The free atom is padding. Shrink it by exactly the added udta size,
                        // keeping every mdat byte at its original file offset.
                        copyRange(channel, out, free.offset + 8L, reducedFreeSize - 8L)
                        copyRange(
                            channel,
                            out,
                            free.offset + free.size,
                            fileSize - (free.offset + free.size),
                        )
                    } else {
                        // mdat precedes moov, so growing moov cannot change media chunk offsets.
                        copyRange(
                            channel,
                            out,
                            moov.offset + moov.size,
                            fileSize - (moov.offset + moov.size),
                        )
                    }
                    output.fd.sync()
                }
            }

            if (backup.exists()) check(backup.delete()) { "Could not clear stale metadata backup" }
            check(file.renameTo(backup)) { "Could not stage original M4A safely" }
            if (!temp.renameTo(file)) {
                backup.renameTo(file)
                error("Could not atomically install M4A with metadata")
            }
            check(backup.delete()) { "Metadata written, but backup cleanup failed" }
            Log.i(TAG, "Embedded recording-start metadata in " + file.name)
            return true
        } catch (e: Exception) {
            if (backup.exists() && !file.exists()) backup.renameTo(file)
            Log.e(TAG, "Could not embed metadata in " + file.name + "; original audio retained", e)
            return false
        } finally {
            temp.delete()
            if (backup.exists() && file.exists()) backup.delete()
        }
    }

    private data class Atom(val offset: Long, val size: Long, val headerSize: Long, val type: String)

    private fun topLevelBoxes(channel: FileChannel, fileSize: Long): List<Atom> {
        val result = mutableListOf<Atom>()
        var offset = 0L
        while (offset < fileSize) {
            val atom = readAtom(channel, offset, fileSize)
            result += atom
            offset += atom.size
        }
        require(offset == fileSize) { "Invalid top-level atom boundaries" }
        return result
    }

    private fun readAtom(channel: FileChannel, offset: Long, limit: Long): Atom {
        val header = ByteBuffer.allocate(16).order(ByteOrder.BIG_ENDIAN)
        channel.position(offset)
        readFully(channel, header, 8)
        header.flip()
        val size32 = header.int.toLong() and 0xFFFF_FFFFL
        val typeBytes = ByteArray(4)
        header.get(typeBytes)
        val type = String(typeBytes, StandardCharsets.ISO_8859_1)
        val size: Long
        val headerSize: Long
        when (size32) {
            0L -> {
                size = limit - offset
                headerSize = 8L
            }
            1L -> {
                header.clear()
                channel.position(offset + 8)
                readFully(channel, header, 8)
                header.flip()
                size = header.long
                headerSize = 16L
            }
            else -> {
                size = size32
                headerSize = 8L
            }
        }
        require(size >= headerSize && offset + size <= limit) { "Invalid " + type + " atom at " + offset }
        return Atom(offset, size, headerSize, type)
    }

    private fun hasChildAtom(parent: ByteArray, type: String): Boolean {
        var offset = 8
        while (offset + 8 <= parent.size) {
            val size = ByteBuffer.wrap(parent, offset, 4).order(ByteOrder.BIG_ENDIAN).int.toLong() and 0xFFFF_FFFFL
            val atomType = String(parent, offset + 4, 4, StandardCharsets.ISO_8859_1)
            if (atomType == type) return true
            if (size < 8 || offset + size > parent.size) return false
            offset += size.toInt()
        }
        return false
    }

    private fun containsDomain(bytes: ByteArray): Boolean =
        String(bytes, StandardCharsets.ISO_8859_1).contains(DOMAIN)

    private fun buildUdta(metadata: CaptureMetadata): ByteArray {
        val tags = linkedMapOf(
            "schema" to SCHEMA,
            "device_id_postfix" to metadata.deviceIdPostfix,
            "recording_started_at" to metadata.recordingStartedAt,
            "recording_started_at_unix" to metadata.recordingStartedAtUnix,
            "recording_sequence" to metadata.recordingSequence,
        )
        val ilstPayload = ByteArrayOutputStream()
        for ((name, value) in tags) {
            ilstPayload.write(atom("----", concat(
                fullBox("mean", DOMAIN.toByteArray(StandardCharsets.UTF_8)),
                fullBox("name", name.toByteArray(StandardCharsets.UTF_8)),
                dataBox(value),
            )))
        }
        // Standard comment fallback for tag readers that do not expose freeform fields.
        ilstPayload.write(atom(
            byteArrayOf(0xA9.toByte(), 'c'.code.toByte(), 'm'.code.toByte(), 't'.code.toByte()),
            dataPayload(metadata.json()),
        ))

        val hdlrPayload = ByteArrayOutputStream().apply {
            write(ByteArray(4)) // version + flags
            write(ByteArray(4)) // pre_defined
            write("mdir".toByteArray(StandardCharsets.ISO_8859_1))
            write(ByteArray(12)) // reserved
            write(0) // empty handler name
        }.toByteArray()
        val metaPayload = concat(
            ByteArray(4), // meta full-box version + flags
            atom("hdlr", hdlrPayload),
            atom("ilst", ilstPayload.toByteArray()),
        )
        return atom("udta", atom("meta", metaPayload))
    }

    private fun fullBox(type: String, payload: ByteArray): ByteArray =
        atom(type, concat(ByteArray(4), payload))

    private fun dataBox(value: String): ByteArray = atom("data", dataPayload(value))

    private fun dataPayload(value: String): ByteArray = concat(
        ByteBuffer.allocate(8).order(ByteOrder.BIG_ENDIAN).putInt(1).putInt(0).array(),
        value.toByteArray(StandardCharsets.UTF_8),
    )

    private fun atom(type: String, payload: ByteArray): ByteArray =
        atom(type.toByteArray(StandardCharsets.ISO_8859_1), payload)

    private fun atom(type: ByteArray, payload: ByteArray): ByteArray {
        require(type.size == 4)
        val size = payload.size.toLong() + 8L
        require(size <= 0xFFFF_FFFFL)
        return ByteBuffer.allocate(size.toInt()).order(ByteOrder.BIG_ENDIAN)
            .putInt(size.toInt()).put(type).put(payload).array()
    }

    private fun concat(vararg arrays: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        arrays.forEach(out::write)
        return out.toByteArray()
    }

    private fun readFully(channel: FileChannel, buffer: ByteBuffer, bytes: Int = buffer.remaining()) {
        var remaining = bytes
        while (remaining > 0) {
            val read = channel.read(buffer)
            require(read > 0) { "Unexpected EOF reading MP4 atom" }
            remaining -= read
        }
    }

    private fun writeFully(channel: FileChannel, buffer: ByteBuffer) {
        while (buffer.hasRemaining()) {
            require(channel.write(buffer) > 0) { "Could not write MP4 metadata atom" }
        }
    }

    private fun copyRange(input: FileChannel, output: FileChannel, start: Long, bytes: Long) {
        var position = start
        var remaining = bytes
        while (remaining > 0L) {
            val copied = input.transferTo(position, remaining, output)
            require(copied > 0L) { "Could not copy original M4A data" }
            position += copied
            remaining -= copied
        }
    }

    private const val MAX_MOOV_BYTES = 64L * 1024L * 1024L
}
