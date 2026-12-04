package org.movinite.admin

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Guards dark-mode contrast: section headings must use the DayNight onSurface color
 * (LocalMsColors.text / colorScheme.onSurface), and the theme must set LocalContentColor
 * so a bare Material3 Text() is not left as default black on a dark background.
 */
class ThemeColorTest {
    private fun src(vararg parts: String): File {
        val roots = listOf(
            File("src/main/java/org/movinite/admin"),
            File("app/src/main/java/org/movinite/admin"),
        )
        for (r in roots) {
            val f = File(r, parts.joinToString(File.separator))
            if (f.exists()) return f
        }
        throw AssertionError("missing source ${parts.joinToString("/")} (cwd=${File(".").canonicalPath})")
    }

    private fun read(vararg parts: String) = src(*parts).readText()

    @Test
    fun themeProvidesContentColorFromOnSurface() {
        val theme = read("ui", "theme", "Theme.kt")
        assertTrue("MoviniteTheme should set colorScheme.onSurface to ms.text", theme.contains("onSurface = ms.text"))
        assertTrue("MoviniteTheme should set colorScheme.onBackground to ms.text", theme.contains("onBackground = ms.text"))
        assertTrue(
            "Without Surface, Material3 Text defaults to black. Theme must provide LocalContentColor.",
            theme.contains("LocalContentColor provides ms.text") || theme.contains("LocalContentColor provides scheme.onSurface"),
        )
    }

    @Test
    fun sectionTitleUsesThemeTextColor() {
        val components = read("ui", "Components.kt")
        assertTrue("MsSectionTitle should exist for page section headings", components.contains("fun MsSectionTitle"))
        val fn = components.substringAfter("fun MsSectionTitle").substringBefore("fun Ms")
        assertTrue("MsSectionTitle must use LocalMsColors text (onSurface / onBackground)", fn.contains("c.text") || fn.contains("onSurface") || fn.contains("onBackground"))
        assertFalse("MsSectionTitle must not hard-code a light-theme near-black", "0xFF1C1B1F" in fn || "Color.Black" in fn)
    }

    @Test
    fun sharingAndUsersHeadingsUseSectionTitle() {
        val admin = read("ui", "screens", "AdminScreens.kt")
        for (heading in listOf("Libraries I share", "Shared with me", "People on this server")) {
            val marker = "MsSectionTitle(\"" + heading
            assertTrue("heading '" + heading + "' should use MsSectionTitle", admin.contains(marker))
            val bare = Regex("(?<![A-Za-z])Text\\(\\s*\"" + Regex.escape(heading) + "\"")
            assertFalse("'" + heading + "' must not be a bare Material3 Text()", bare.containsMatchIn(admin))
        }
    }

    @Test
    fun screensDoNotHardCodeLightThemeTextColor() {
        val screens = src("ui", "screens")
        val hits = mutableListOf<String>()
        screens.walkTopDown().filter { it.extension == "kt" }.forEach { f ->
            f.readLines().forEachIndexed { i, line ->
                if ("0xFF1C1B1F" in line || "Color.Black" in line || "LightColors.text" in line) {
                    hits.add("${f.name}:${i + 1}:$line")
                }
            }
        }
        assertTrue("hard-coded dark-on-light text colors in screens:\n${hits.joinToString("\n")}", hits.isEmpty())
    }

    @Test
    fun inviteServerIsTheCreateLinkRoute() {
        val root = read("ui", "AppRoot.kt")
        assertTrue("Invite a server should open the create-link screen", root.contains("go(\"invite-server\")"))
        assertTrue("invite-server route should render InviteServerScreen", root.contains("InviteServerScreen"))
        assertTrue("Add to my server should stay the redeem screen", root.contains("AddShareScreen"))
        val sharing = root.lineSequence().first { "SharingScreen(" in it }
        assertTrue("SharingScreen must pass the invite-server route, not only add-share", "invite-server" in sharing)
    }
}
