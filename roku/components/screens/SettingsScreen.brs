sub init()
    m.top.width = 1920
    m.top.height = 1080
    ApplySceneBackground(m.top)
    scrim = m.top.FindNode("scrim")
    if scrim <> invalid
        scrim.color = "0x0F1115FF"
        scrim.width = 1920
        scrim.height = 1080
        scrim.translation = [0, 0]
    end if
    ApplyFont(m.top.FindNode("title"), UiTitleFont())
    ApplyFont(m.top.FindNode("info"), UiBodyFont())
    m.rail = m.top.FindNode("rail")
    m.rail.observeField("selected", "onRail")
    m.menu = m.top.FindNode("menu")
    ApplyFont(m.menu, UiInputFont())
    m.labels = ["Sign out", "Change server"]
    content = CreateObject("roSGNode", "ContentNode")
    for each lab in m.labels
        content.CreateChild("ContentNode").title = lab
    end for
    m.menu.content = content
    m.menu.observeField("itemSelected", "onMenuSelected")
    m.navClock = invalid
    caps = m.global.caps
    lines = []
    lines.Push("Signed in as " + FirstNonEmpty(m.global.username, "(your account)"))
    ' 1.0.23: while the channel talks to the server over the home network, show the
    ' saved address as the server and the direct one as how it is connected.
    if IsNonEmpty(m.global.publicUrl)
        lines.Push("Server  " + m.global.publicUrl)
        lines.Push("Connection  home network, direct (" + UrlHost(m.global.serverUrl) + ")")
    else
        lines.Push("Server  " + m.global.serverUrl)
    end if
    lines.Push("App  MOXMUS for Roku " + AppVersion())
    if caps <> invalid
        bits = []
        if caps.hevc then bits.Push("HEVC")
        if caps.hevc10 then bits.Push("Main10")
        if caps.hdr10 then bits.Push("HDR10")
        if caps.hlg then bits.Push("HLG")
        if caps.dv then bits.Push("Dolby Vision")
        if caps.eac3 then bits.Push("E-AC-3")
        if caps.ac3 then bits.Push("AC-3")
        lines.Push("This TV  " + AsStr(caps.disp) + "px  " + JoinBits(bits))
    end if
    lines.Push("Matroska files are remuxed or transcoded; MP4 can Direct Play when this Roku can decode it.")
    m.top.FindNode("info").text = JoinLines(lines)
    m.menu.jumpToItem = 0
    m.menu.SetFocus(true)
end sub



function JoinBits(bits as Object) as String
    if bits.Count() = 0 then return ""
    s = bits[0]
    i = 1
    while i < bits.Count()
        s = s + " - " + bits[i]
        i = i + 1
    end while
    return s
end function

function JoinLines(lines as Object) as String
    s = lines[0]
    i = 1
    while i < lines.Count()
        s = s + chr(10) + lines[i]
        i = i + 1
    end while
    return s
end function

' Why this screen has no paint() any more: 1.0.4 and 1.0.5 drew the highlight from
' b.HasFocus(), and SetFocus() does not necessarily show up there in the same tick, so
' the repaint ran with every button reporting unfocused. Focus moved; the white
' highlight did not. The LabelList in SettingsScreen.xml is drawn by the firmware, so
' there is no longer a drawn state that can disagree with the focus chain.

sub onShown()
    onResumed()
end sub

sub onResumed()
    if m.menu <> invalid then m.menu.SetFocus(true)
end sub

sub onMenuSelected()
    chooseRow(m.menu.itemSelected, "itemSelected")
end sub

' Two firmware behaviours have to be covered, and which one applies is not something
' this code can tell from the outside:
'   * `itemSelected` notifies on CHANGE, so pressing OK on row 0 while the field is
'     already 0 raises nothing - the first press on "Sign out" would do nothing.
'   * if the LabelList consumes OK itself, the screen's onKeyEvent never sees it.
' So both routes dispatch, and this debounce makes a double fire harmless.
sub chooseRow(idx as Integer, via as String)
    if idx < 0 or idx > m.labels.Count() - 1 then return
    if m.navClock <> invalid and m.navClock.TotalMilliseconds() < 700
        FocusLog("settings ignore duplicate select via " + via)
        return
    end if
    m.navClock = CreateObject("roTimespan")
    FocusLog("settings selected " + AsStr(idx) + " (" + m.labels[idx] + ") via " + via)
    if idx = 0
        Nav(m.top, { action: "signout" })
    else if idx = 1
        Nav(m.top, { action: "setup" })
    end if
end sub

sub onRail()
    a = m.rail.selected
    if a = "home" then Nav(m.top, { action: "home" })
    if a = "search" then Nav(m.top, { action: "search" })
    if a = "libraries" then Nav(m.top, { action: "libraries" })
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    ' The LabelList handles up/down and raises itemSelected on OK itself. Only the
    ' moves between the rail and the list are ours.
    if key = "OK" or key = "play"
        ' Only reached when the list did NOT consume the key.
        if m.menu <> invalid and m.menu.IsInFocusChain()
            chooseRow(AsInt(m.menu.itemFocused), "key")
            return true
        end if
        return false
    else if key = "left"
        m.rail.callFunc("focusCurrent")
        return true
    else if key = "right"
        if m.rail <> invalid and m.rail.IsInFocusChain() and m.menu <> invalid
            m.menu.SetFocus(true)
            return true
        end if
        return false
    end if
    return false
end function
