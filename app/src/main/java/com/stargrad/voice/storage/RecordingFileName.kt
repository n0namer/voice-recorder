package com.stargrad.voice.storage

/** Order-independent parser for the labelled fields used in Stargrad Voice filenames. */
internal object RecordingFileName {
    fun field(fileName: String, marker: String, valuePattern: String): String? {
        val leafName = fileName.substringAfterLast('/').substringAfterLast('\\')
        val withoutPart = leafName.removeSuffix(".part")
        val baseName = withoutPart.substringBeforeLast('.', withoutPart)
        val tokens = baseName.split('_')
        val token = tokens.firstOrNull { it.startsWith(marker) } ?: return null
        val value = token.removePrefix(marker)
        return value.takeIf { matches(it, valuePattern) }
    }

    private fun matches(value: String, pattern: String): Boolean = when (pattern) {
        "\\d{3}" -> digits(value, 3)
        "\\d{6}" -> digits(value, 6)
        "\\d{8}" -> digits(value, 8)
        "\\d{10}" -> digits(value, 10)
        "\\d{6}[+-]\\d{4}" ->
            value.length == 11 && digits(value.substring(0, 6), 6) &&
                (value[6] == '+' || value[6] == '-') && digits(value.substring(7), 4)
        "\\d{8}T\\d{6}[+-]\\d{4}" ->
            value.length == 20 && digits(value.substring(0, 8), 8) &&
                value[8] == 'T' && digits(value.substring(9, 15), 6) &&
                (value[15] == '+' || value[15] == '-') && digits(value.substring(16), 4)
        "[A-Za-z0-9]{6}" -> value.length == 6 && value.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' }
        "[A-Za-z0-9]{4}" -> value.length == 4 && value.all {
            it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9'
        }
        else -> false
    }

    private fun digits(value: String, expectedLength: Int): Boolean =
        value.length == expectedLength && value.all { it in '0'..'9' }
}
