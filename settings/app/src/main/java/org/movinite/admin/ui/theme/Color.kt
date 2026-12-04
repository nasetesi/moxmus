package org.movinite.admin.ui.theme

import androidx.compose.ui.graphics.Color

/** Dark palette from the MOXMUS web UI. Accent fill is #8424EA in both themes. */
object DarkColors {
    val bg = Color(0xFF0F1115)
    val panel = Color(0xFF171A21)
    val panel2 = Color(0xFF1F232C)
    val line = Color(0xFF2A2F3A)
    val text = Color(0xFFE8E9EC)
    val muted = Color(0xFF8D93A0)
    val accFill = Color(0xFF8424EA)
    val accFillH = Color(0xFF6A16C4)
    val onAcc = Color(0xFFFFFFFF)
    val accText = Color(0xFFB07CFF)
    val acc2 = Color(0xFFD4BBFF)
    val accTint = Color(0xFF26163D)
    val ok = Color(0xFF3FB950)
    val warn = Color(0xFFE5A00D)
    val bad = Color(0xFFE5534B)
}

/** Light palette matched to the same accent, AA contrast on pale lavender-gray. */
object LightColors {
    val bg = Color(0xFFF6F3FA)
    val panel = Color(0xFFFFFFFF)
    val panel2 = Color(0xFFF0EBF7)
    val line = Color(0xFFE3DDEE)
    val text = Color(0xFF1C1B1F)
    val muted = Color(0xFF5E5868)
    val accFill = Color(0xFF8424EA)
    val accFillH = Color(0xFF6A16C4)
    val onAcc = Color(0xFFFFFFFF)
    val accText = Color(0xFF6A16C4)
    val acc2 = Color(0xFF5B14B0)
    val accTint = Color(0xFFF0E6FF)
    val ok = Color(0xFF1B7F32)
    val warn = Color(0xFF9A6B00)
    val bad = Color(0xFFB42318)
}

data class MsColors(
    val bg: Color,
    val panel: Color,
    val panel2: Color,
    val line: Color,
    val text: Color,
    val muted: Color,
    val accFill: Color,
    val accFillH: Color,
    val onAcc: Color,
    val accText: Color,
    val acc2: Color,
    val accTint: Color,
    val ok: Color,
    val warn: Color,
    val bad: Color,
    val isDark: Boolean,
)

fun msColors(dark: Boolean) = if (dark) MsColors(
    DarkColors.bg, DarkColors.panel, DarkColors.panel2, DarkColors.line, DarkColors.text,
    DarkColors.muted, DarkColors.accFill, DarkColors.accFillH, DarkColors.onAcc, DarkColors.accText,
    DarkColors.acc2, DarkColors.accTint, DarkColors.ok, DarkColors.warn, DarkColors.bad, true
) else MsColors(
    LightColors.bg, LightColors.panel, LightColors.panel2, LightColors.line, LightColors.text,
    LightColors.muted, LightColors.accFill, LightColors.accFillH, LightColors.onAcc, LightColors.accText,
    LightColors.acc2, LightColors.accTint, LightColors.ok, LightColors.warn, LightColors.bad, false
)
