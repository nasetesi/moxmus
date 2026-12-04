package org.movinite.admin.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.movinite.admin.ui.theme.LocalMsColors
import kotlin.math.abs

@Composable
fun MsCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val c = LocalMsColors.current
    Column(
        modifier
            .fillMaxWidth()
            .border(1.dp, c.line, RoundedCornerShape(14.dp))
            .background(c.panel, RoundedCornerShape(14.dp))
            .padding(14.dp),
        content = content,
    )
}

@Composable
fun MsKicker(text: String) {
    val c = LocalMsColors.current
    Text(text.uppercase(), color = c.muted, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.2.sp)
}

@Composable
fun MsTitle(text: String) {
    val c = LocalMsColors.current
    Text(text, color = c.text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
}

@Composable
fun MsSectionTitle(text: String, modifier: Modifier = Modifier) {
    val c = LocalMsColors.current
    // c.text is the same as colorScheme.onSurface / onBackground in MoviniteTheme.
    Text(text, color = c.text, fontSize = 16.sp, fontWeight = FontWeight.Bold, modifier = modifier)
}

@Composable
fun MsCheckRow(title: String, checked: Boolean, onChange: (Boolean) -> Unit, meta: String? = null) {
    val c = LocalMsColors.current
    Row(
        Modifier
            .fillMaxWidth()
            .clickable { onChange(!checked) }
            .padding(vertical = 4.dp)
            .semantics { contentDescription = title + if (checked) ", selected" else ", not selected" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        androidx.compose.material3.Checkbox(
            checked = checked,
            onCheckedChange = onChange,
            colors = androidx.compose.material3.CheckboxDefaults.colors(
                checkedColor = c.accFill,
                checkmarkColor = c.onAcc,
                uncheckedColor = c.muted,
            ),
        )
        Column(Modifier.padding(start = 4.dp)) {
            MsTitle(title)
            if (!meta.isNullOrBlank()) MsMeta(meta)
        }
    }
}

@Composable
fun MsMeta(text: String) {
    val c = LocalMsColors.current
    Text(text, color = c.muted, fontSize = 12.5.sp)
}

@Composable
fun MsPill(text: String, kind: String = "neutral") {
    val c = LocalMsColors.current
    val (fg, bg, br) = when (kind) {
        "ok" -> Triple(c.ok, c.ok.copy(alpha = 0.12f), c.ok.copy(alpha = 0.35f))
        "warn" -> Triple(c.warn, c.warn.copy(alpha = 0.12f), c.warn.copy(alpha = 0.35f))
        "bad" -> Triple(c.bad, c.bad.copy(alpha = 0.12f), c.bad.copy(alpha = 0.35f))
        "acc" -> Triple(c.acc2, c.accTint, c.accFill.copy(alpha = 0.35f))
        else -> Triple(c.muted, c.panel2, c.line)
    }
    Text(
        text,
        color = fg,
        fontSize = 11.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = Modifier
            .border(1.dp, br, RoundedCornerShape(50))
            .background(bg, RoundedCornerShape(50))
            .padding(horizontal = 8.dp, vertical = 3.dp),
    )
}

@Composable
fun MsBtn(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, desc: String? = null, onClick: () -> Unit) {
    val c = LocalMsColors.current
    Button(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.semantics { contentDescription = desc ?: text },
        colors = ButtonDefaults.buttonColors(containerColor = c.accFill, contentColor = c.onAcc, disabledContainerColor = c.accFill.copy(alpha = 0.4f)),
        shape = RoundedCornerShape(10.dp),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
    ) { Text(text, fontWeight = FontWeight.SemiBold) }
}

@Composable
fun MsGhost(text: String, modifier: Modifier = Modifier, danger: Boolean = false, desc: String? = null, onClick: () -> Unit) {
    val c = LocalMsColors.current
    OutlinedButton(
        onClick = onClick,
        modifier = modifier.semantics { contentDescription = desc ?: text },
        colors = ButtonDefaults.outlinedButtonColors(contentColor = if (danger) c.bad else c.text),
        border = BorderStroke(1.dp, if (danger) c.bad else c.line),
        shape = RoundedCornerShape(10.dp),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
    ) { Text(text, fontWeight = FontWeight.SemiBold, fontSize = 13.sp) }
}

@Composable
fun MsField(label: String, value: String, onChange: (String) -> Unit, password: Boolean = false, keyboard: KeyboardType = KeyboardType.Text) {
    val c = LocalMsColors.current
    Column(Modifier.fillMaxWidth().padding(bottom = 12.dp)) {
        Text(label, color = c.muted, fontSize = 12.5.sp, modifier = Modifier.padding(bottom = 6.dp))
        OutlinedTextField(
            value = value,
            onValueChange = onChange,
            singleLine = true,
            visualTransformation = if (password) PasswordVisualTransformation() else VisualTransformation.None,
            keyboardOptions = KeyboardOptions(keyboardType = if (password) KeyboardType.Password else keyboard),
            modifier = Modifier.fillMaxWidth().semantics { contentDescription = label },
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = c.accFill,
                unfocusedBorderColor = c.line,
                focusedContainerColor = c.panel2,
                unfocusedContainerColor = c.panel2,
                focusedTextColor = c.text,
                unfocusedTextColor = c.text,
            ),
            shape = RoundedCornerShape(10.dp),
        )
    }
}

@Composable
fun MsToggle(title: String, hint: String, on: Boolean, onChange: (Boolean) -> Unit) {
    val c = LocalMsColors.current
    Row(
        Modifier.fillMaxWidth().semantics { contentDescription = "$title, ${if (on) "on" else "off"}" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            MsTitle(title)
            MsMeta(hint)
        }
        Switch(
            checked = on,
            onCheckedChange = onChange,
            colors = SwitchDefaults.colors(checkedTrackColor = c.accFill, checkedThumbColor = c.onAcc),
        )
    }
}

@Composable
fun MsRow(title: String, meta: String? = null, onClick: (() -> Unit)? = null, trailing: @Composable (() -> Unit)? = null) {
    val c = LocalMsColors.current
    Row(
        Modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(vertical = 10.dp)
            .semantics { contentDescription = title + (meta?.let { ", $it" } ?: "") },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            MsTitle(title)
            if (!meta.isNullOrBlank()) MsMeta(meta)
        }
        trailing?.invoke()
        if (onClick != null && trailing == null) {
            Icon(Icons.Default.ChevronRight, contentDescription = null, tint = c.muted)
        }
    }
}

@Composable
fun MsState(loading: Boolean, error: String?, empty: String? = null, onRetry: (() -> Unit)? = null, content: @Composable () -> Unit) {
    val c = LocalMsColors.current
    when {
        loading -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            CircularProgressIndicator(color = c.accFill, modifier = Modifier.semantics { contentDescription = "Loading" })
        }
        error != null -> Column(Modifier.fillMaxWidth().padding(8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(error, color = c.bad)
            if (onRetry != null) {
                Spacer(Modifier.height(12.dp))
                MsGhost("Try again", onClick = onRetry)
            }
        }
        else -> content()
    }
}

@Composable
fun MsTopBar(
    title: String,
    serverLabel: String?,
    serverOk: Boolean = true,
    initials: String? = null,
    onBack: (() -> Unit)? = null,
    onServer: (() -> Unit)? = null,
) {
    val c = LocalMsColors.current
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) {
            IconButton(onClick = onBack, modifier = Modifier.semantics { contentDescription = "Back" }) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = null, tint = c.accText)
            }
        }
        Text(title, color = c.text, fontWeight = FontWeight.Bold, fontSize = 17.sp, modifier = Modifier.weight(1f))
        if (!serverLabel.isNullOrBlank()) {
            Row(
                Modifier
                    .clip(RoundedCornerShape(50))
                    .border(1.dp, c.line.copy(alpha = 0.8f), RoundedCornerShape(50))
                    .background(c.panel2)
                    .clickable(enabled = onServer != null, onClick = { onServer?.invoke() })
                    .padding(horizontal = 10.dp, vertical = 6.dp)
                    .semantics { contentDescription = "Server $serverLabel, tap to switch" },
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.size(8.dp).background(if (serverOk) c.ok else c.bad, CircleShape))
                Spacer(Modifier.width(7.dp))
                Text(serverLabel, color = c.text, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                Icon(Icons.Default.ArrowDropDown, contentDescription = null, tint = c.muted, modifier = Modifier.size(18.dp))
            }
            Spacer(Modifier.width(8.dp))
        }
        if (!initials.isNullOrBlank()) {
            Box(
                Modifier.size(32.dp).background(c.accFill, CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                Text(initials, color = c.onAcc, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            }
        }
    }
}

data class TabItem(val id: String, val label: String, val icon: ImageVector)

fun tabItems() = listOf(
    TabItem("home", "Home", Icons.Default.Home),
    TabItem("libraries", "Libraries", Icons.Default.VideoLibrary),
    TabItem("activity", "Activity", Icons.Default.ShowChart),
    TabItem("sharing", "Sharing", Icons.Default.Share),
    TabItem("more", "More", Icons.Default.MoreHoriz),
)

@Composable
fun MsBottomBar(current: String, onSelect: (String) -> Unit) {
    val c = LocalMsColors.current
    NavigationBar(containerColor = c.panel, contentColor = c.muted, tonalElevation = 0.dp) {
        tabItems().forEach { t ->
            val sel = current == t.id
            NavigationBarItem(
                selected = sel,
                onClick = { onSelect(t.id) },
                icon = { Icon(t.icon, contentDescription = t.label) },
                label = { Text(t.label, fontSize = 10.5.sp, fontWeight = FontWeight.SemiBold) },
                colors = NavigationBarItemDefaults.colors(
                    selectedIconColor = c.acc2,
                    selectedTextColor = c.acc2,
                    unselectedIconColor = c.muted,
                    unselectedTextColor = c.muted,
                    indicatorColor = c.accTint,
                ),
            )
        }
    }
}

/** Left-edge swipe right, used on detail screens alongside the system back gesture. */
fun Modifier.edgeSwipeBack(enabled: Boolean, onBack: () -> Unit): Modifier {
    if (!enabled) return this
    return pointerInput(onBack) {
        val edge = 40.dp.toPx()
        val slop = 72.dp.toPx()
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            if (down.position.x > edge) return@awaitEachGesture
            val startX = down.position.x
            var triggered = false
            while (true) {
                val event = awaitPointerEvent()
                val change = event.changes.firstOrNull() ?: break
                val dx = change.position.x - startX
                if (!triggered && dx > slop) {
                    triggered = true
                    onBack()
                    change.consume()
                }
                if (!change.pressed) break
            }
        }
    }
}

/** Horizontal swipe to move between peer tabs (for example Now, Recent, History). */
fun Modifier.tabSwipe(onPrev: () -> Unit, onNext: () -> Unit): Modifier = pointerInput(onPrev, onNext) {
    val slop = 64.dp.toPx()
    awaitEachGesture {
        val down = awaitFirstDown(requireUnconsumed = false)
        var triggered = false
        while (true) {
            val event = awaitPointerEvent()
            val change = event.changes.firstOrNull() ?: break
            val dx = change.position.x - down.position.x
            val dy = change.position.y - down.position.y
            if (!triggered && abs(dx) > slop && abs(dx) > abs(dy) * 1.5f) {
                triggered = true
                if (dx < 0) onNext() else onPrev()
                change.consume()
            }
            if (!change.pressed) break
        }
    }
}
