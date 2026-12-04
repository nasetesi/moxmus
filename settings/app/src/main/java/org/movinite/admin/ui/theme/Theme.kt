package org.movinite.admin.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.compose.material3.Typography

val LocalMsColors = staticCompositionLocalOf { msColors(true) }

private val typography = Typography(
    headlineLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Bold, fontSize = 26.sp, letterSpacing = (-0.5).sp),
    headlineMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Bold, fontSize = 20.sp),
    titleLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.SemiBold, fontSize = 17.sp),
    titleMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.SemiBold, fontSize = 15.sp),
    bodyLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 15.sp),
    bodyMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 13.5.sp),
    labelSmall = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.SemiBold, fontSize = 11.sp, letterSpacing = 1.2.sp),
)

@Composable
fun MoviniteTheme(darkTheme: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    val ms = msColors(darkTheme)
    val scheme = if (darkTheme) darkColorScheme(
        primary = ms.accFill,
        onPrimary = ms.onAcc,
        secondary = ms.accText,
        background = ms.bg,
        onBackground = ms.text,
        surface = ms.panel,
        onSurface = ms.text,
        surfaceVariant = ms.panel2,
        onSurfaceVariant = ms.muted,
        outline = ms.line,
        error = ms.bad,
        tertiary = ms.ok,
    ) else lightColorScheme(
        primary = ms.accFill,
        onPrimary = ms.onAcc,
        secondary = ms.accText,
        background = ms.bg,
        onBackground = ms.text,
        surface = ms.panel,
        onSurface = ms.text,
        surfaceVariant = ms.panel2,
        onSurfaceVariant = ms.muted,
        outline = ms.line,
        error = ms.bad,
        tertiary = ms.ok,
    )
    // Provide LocalContentColor here: screens use Modifier.background, not Surface, so
    // a bare Material3 Text() would otherwise stay default black in dark mode.
    CompositionLocalProvider(LocalMsColors provides ms, LocalContentColor provides ms.text) {
        MaterialTheme(colorScheme = scheme, typography = typography, content = content)
    }
}
