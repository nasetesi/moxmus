sub init()
    m.art = m.top.FindNode("art")
    m.border = m.top.FindNode("border")
    m.ringOuter = m.top.FindNode("ringOuter")
    m.scaleGroup = m.top.FindNode("scaleGroup")
    m.progressBg = m.top.FindNode("progressBg")
    m.progressFg = m.top.FindNode("progressFg")
    if m.scaleGroup <> invalid then m.scaleGroup.scaleRotateCenter = [108, 141]
    m.pendingUrl = ""
    m.tries = 0
    m.retryTimer = CreateObject("roSGNode", "Timer")
    m.retryTimer.duration = 0.4
    m.retryTimer.repeat = false
    m.retryTimer.observeField("fire", "onRetry")
    if m.art <> invalid then m.art.observeField("loadStatus", "onArtStatus")
end sub

sub onContent()
    c = m.top.itemContent
    if c = invalid then return
    url = ""
    if c.FHDPosterUrl <> invalid then url = c.FHDPosterUrl
    if url = "" and c.fhdposterurl <> invalid then url = c.fhdposterurl
    if url = "" and c.HDPosterUrl <> invalid then url = c.HDPosterUrl
    if url = "" and c.hdposterurl <> invalid then url = c.hdposterurl
    if url = "" and c.SDPosterUrl <> invalid then url = c.SDPosterUrl
    m.tries = 0
    m.pendingUrl = url
    m.art.uri = url
    pct = 0.0
    if c.progressPct <> invalid then pct = AsFloat(c.progressPct)
    if pct > 2
        m.progressBg.visible = true
        w = 180.0 * pct / 100.0
        if w < 2 then w = 2
        if w > 180 then w = 180
        m.progressFg.width = w
    else
        m.progressBg.visible = false
    end if
end sub

sub onArtStatus()
    if m.art = invalid then return
    st = AsStr(m.art.loadStatus)
    if st = "failed" and m.pendingUrl <> "" and m.tries < 2
        m.tries = m.tries + 1
        if m.retryTimer <> invalid
            m.retryTimer.control = "stop"
            m.retryTimer.control = "start"
        else
            onRetry()
        end if
    end if
end sub

sub onRetry()
    if m.art = invalid or m.pendingUrl = "" then return
    m.art.uri = ""
    m.art.uri = m.pendingUrl
end sub

sub onFocusPct()
    applyFocus(m.top.focusPercent <> invalid and m.top.focusPercent > 0.5)
end sub

sub onItemFocus()
    applyFocus(m.top.itemHasFocus = true)
end sub

sub applyFocus(on as Boolean)
    if on
        if m.ringOuter <> invalid then m.ringOuter.opacity = 1
        if m.border <> invalid then m.border.opacity = 1
        m.scaleGroup.scale = [1.08, 1.08]
    else
        ' itemHasFocus and focusPercent can fire out of order; only hide the
        ' ring when neither says the item is focused.
        if m.top.itemHasFocus = true then return
        if m.top.focusPercent <> invalid and m.top.focusPercent > 0.5 then return
        if m.ringOuter <> invalid then m.ringOuter.opacity = 0
        if m.border <> invalid then m.border.opacity = 0
        m.scaleGroup.scale = [1, 1]
    end if
end sub
