sub init()
    m.video = m.top.FindNode("video")
    m.wait = m.top.FindNode("wait")
    m.waitScrim = m.top.FindNode("waitScrim")
    m.waitLabel = m.top.FindNode("waitLabel")
    m.ringTrack = m.top.FindNode("ringTrack")
    m.ringFill = m.top.FindNode("ringFill")
    m.ringSpin = m.top.FindNode("ringSpin")
    m.ringSpinAnim = m.top.FindNode("ringSpinAnim")
    m.playStartFrac = invalid
    m.bufferFrac = invalid
    m.playStartBusy = false
    m.sawPlaying = false
    m.posAtPlay = -1
    m.playStartTask = invalid
    m.hud = m.top.FindNode("hud")
    m.hudTitle = m.top.FindNode("hudTitle")
    m.hudTime = m.top.FindNode("hudTime")
    m.barFg = m.top.FindNode("barFg")
    m.item = invalid
    m.pb = invalid
    m.mode = ""
    m.tried = {}
    m.position = 0
    m.streamBase = 0
    m.subDelayMs = 0
    m.restarting = false
    m.restartPos = 0
    m.subFailed = false
    m.forcedProfile = ""
    m.startRetries = 0
    m.duration = 0
    m.burn = 0
    m.audio = 0
    m.subKey = ""
    m.subKind = ""
    m.closing = false
    m.startWatch = createObject("roSGNode", "Timer")
    ' 12s was too short for a cold transcode: the server has to spin up ffmpeg and
    ' encode from the seek point before any segment is playable, so the watchdog
    ' fired, "No picture yet" appeared, and the retry then succeeded because the
    ' segments existed by then. Set per-mode in startMode().
    m.startWatch.duration = 12
    m.startWatch.repeat = false
    m.startWatch.observeField("fire", "onStartTimeout")
    ' 1.0.23: a share that has stopped answering (server 2.9.4 answers 503 with a
    ' sentence and Retry-After instead of hanging). See probeShare().
    m.shareTimer = createObject("roSGNode", "Timer")
    m.shareTimer.duration = 30
    m.shareTimer.repeat = false
    m.shareTimer.observeField("fire", "onShareRetry")
    m.shareTries = 0
    m.shareProbed = false
    m.shareProbeBusy = false
    m.probeThen = ""
    m.pendingReason = ""
    ' Assigning content and calling "play" in the same tick as "stop" is ignored by
    ' the Video node - it is still tearing the old stream down. That is why an
    ' in-player restart (caption or quality change) hung while backing out and
    ' resuming worked. Restarts are deferred through this timer.
    m.restartTimer = createObject("roSGNode", "Timer")
    m.restartTimer.duration = 0.4
    m.restartTimer.repeat = false
    m.restartTimer.observeField("fire", "onRestartTimer")
    m.pendingMode = invalid
    m.stalls = 0
    m.stallClock = invalid
    ' Retry-After on the subtitle endpoint is 3s; match it rather than guessing.
    m.cueTicking = false
    m.cueTimer = createObject("roSGNode", "Timer")
    m.cueTimer.duration = 0.25
    m.cueTimer.repeat = true
    m.cueTimer.observeField("fire", "onCueTick")
    m.reportedPlaying = false
    m.vttTries = 0
    m.vttTimer = createObject("roSGNode", "Timer")
    m.vttTimer.duration = 3
    m.vttTimer.repeat = false
    m.vttTimer.observeField("fire", "onVttRetry")
    m.progTimer = createObject("roSGNode", "Timer")
    m.progTimer.duration = 10
    m.progTimer.repeat = true
    m.progTimer.observeField("fire", "onProgressTick")
    m.hudTimer = createObject("roSGNode", "Timer")
    ' 6s, not 4: reaching a chip takes an Up then an OK, and the guard below needs
    ' the HUD still visible for the second press to count.
    m.hudTimer.duration = 6
    m.hudTimer.repeat = false
    m.hudTimer.observeField("fire", "onHudHide")
    m.video.observeField("state", "onState")
    m.video.observeField("position", "onPosition")
    m.video.observeField("duration", "onDuration")
    m.video.observeField("errorCode", "onError")
    m.video.observeField("bufferingStatus", "onBufferingStatus")
    ' "*" is swallowed by the Video node; PlayerVideo re-raises it here.
    m.video.observeField("captionsKey", "onCaptionsKey")
    ' The Video node owns the remote while it has focus; PlayerVideo re-raises the
    ' keys this screen implements so they are not swallowed by its stock transport.
    m.video.observeField("screenKey", "onScreenKey")
    hideStockBars()
    m.ringPoll = createObject("roSGNode", "Timer")
    m.ringPoll.duration = 0.5
    m.ringPoll.repeat = true
    m.ringPoll.observeField("fire", "onRingPoll")
    setRingProgress(invalid)
    if m.ringSpinAnim <> invalid then m.ringSpinAnim.control = "start"
    ApplyFont(m.top.FindNode("hudTitle"), UiInputFont())
    ApplyFont(m.top.FindNode("hudTime"), UiBodyFont())
    ApplyFont(m.top.FindNode("waitLabel"), UiBodyFont())
    for each nm in ["hudTitle","hudMeta","hudTime","hudLeft","chipCap","chipQ"]
        n = m.top.FindNode(nm)
        if nm = "hudTitle" then ApplyFont(n, UiInputFont()) else ApplyFont(n, UiBodyFont())
    end for
    m.hudTitleN = m.top.FindNode("hudTitle")
    m.hudTitleFitted = ""
    m.hudMeta   = m.top.FindNode("hudMeta")
    m.hudLeft   = m.top.FindNode("hudLeft")
    m.barKnob   = m.top.FindNode("barKnob")
    m.tPlay     = m.top.FindNode("tPlay")
    m.tBack     = m.top.FindNode("tBack")
    m.tFwd      = m.top.FindNode("tFwd")
    m.tPlayBg   = m.top.FindNode("tPlayBg")
    m.chipCapBg = m.top.FindNode("chipCapBg")
    m.chipQBg   = m.top.FindNode("chipQBg")
    m.chipCapL  = m.top.FindNode("chipCap")
    m.chipQL    = m.top.FindNode("chipQ")
    ' "transport" or "chips". Tracked here rather than with real focus: the chips are
    ' plain Posters, so no new SceneGraph focus surface is introduced.
    m.hudZone = "transport"
    m.chipIdx = 0
    m.qMenu = m.top.FindNode("qMenu")
    m.qList = m.top.FindNode("qList")
    m.qTitle = m.top.FindNode("qTitle")
    m.qHint = m.top.FindNode("qHint")
    ApplyFont(m.qTitle, UiTitleFont())
    ApplyFont(m.qHint, UiBodyFont())
    if m.qList <> invalid
        ApplyFont(m.qList, UiKeyFont())
        m.qList.observeField("itemSelected", "onQualitySelected")
    end if
    m.capMenu = m.top.FindNode("capMenu")
    m.capList = m.top.FindNode("capList")
    m.capTitle = m.top.FindNode("capTitle")
    m.capHint = m.top.FindNode("capHint")
    ApplyFont(m.capTitle, UiTitleFont())
    ApplyFont(m.capHint, UiBodyFont())
    if m.capList <> invalid
        ApplyFont(m.capList, UiKeyFont())
        m.capList.observeField("itemSelected", "onCapSelected")
    end if
    m.cueBox = m.top.FindNode("cueBox")
    m.cueLabel = m.top.FindNode("cueLabel")
    m.cueShadow = m.top.FindNode("cueShadow")
    if m.cueLabel <> invalid then ApplyFont(m.cueLabel, UiInputFont())
    if m.cueShadow <> invalid then ApplyFont(m.cueShadow, UiInputFont())
    m.cues = []
    m.cueIdx = -1
    m.video.SetFocus(true)
end sub

sub onShown()
    if m.video <> invalid then m.video.SetFocus(true)
end sub

sub onParams()
    p = m.top.params
    if p = invalid or p.item = invalid then return
    m.item = p.item
    m.options = p.options
    if m.options = invalid then m.options = {}
    m.position = AsFloat(m.item.position)
    if m.options.resume = false then m.position = 0
    ' An explicit start wins over both. Details uses `position`; a play-on command
    ' carries `start_s`. Accepting only one of those silently dropped the other -
    ' a play-on request with a start point began at the saved resume point instead.
    if m.options.position <> invalid then m.position = AsFloat(m.options.position)
    if m.options.start <> invalid then m.position = AsFloat(m.options.start)
    ' Caption timing is no longer adjustable: cues are drawn on a 0.25s tick read
    ' straight off the Video node, in title time, so there is nothing left to nudge.
    m.subDelayMs = 0
    m.duration = AsFloat(m.item.duration)
    m.hudTitle.text = ItemTitle(m.item)
    if AsStr(m.item.kind) = "episode"
        bit = EpCode(m.item)
        if bit <> "" then m.hudTitle.text = ItemTitle(m.item) + "  " + bit
    end if
    if AsInt(m.item.id) = 0
        m.waitLabel.text = "This title cannot be played."
        return
    end if
    ' caption choice from options
    if m.options.subKey <> invalid then m.subKey = AsStr(m.options.subKey)
    if m.options.subKind <> invalid then m.subKind = AsStr(m.options.subKind)
    if m.options.burn <> invalid then m.burn = AsInt(m.options.burn)
    if m.options.audio <> invalid then m.audio = AsInt(m.options.audio)
    loadDetail()
end sub

sub loadDetail()
    showWait("Starting...", true)
    Api(m.top, { method: "GET", path: "/api/items/" + AsStr(AsInt(m.item.id)) + "?" + m.global.capsQuery, id: "item" })
end sub

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid then return
    if resp.id = "item"
        if not resp.ok
            if resp.status = 503
                shareDown(AsStr(resp.error), AsInt(resp.retryAfter))
                return
            end if
            m.waitLabel.text = FirstNonEmpty(resp.error, "Could not start playback")
            return
        end if
        m.item = resp.json
        ' Play from start passes resume=false and position=0; do not overwrite that with saved progress after loadDetail.
        if m.position <= 0 and m.options.resume <> false then m.position = AsFloat(m.item.position)
        if m.duration <= 0 then m.duration = AsFloat(m.item.duration)
        m.pb = m.item.playback
        ' The server already knows this title's share is down: ask before starting
        ' the Video node, so the reason shows at once rather than after the start
        ' watchdog has run out on every delivery mode in turn.
        if m.item.offline = true
            probeShare("start", "")
            return
        end if
        startBest()
    else if resp.id = "vtt"
        if not resp.ok
            FocusLog("vtt fetch failed status=" + AsStr(resp.status) + " err=" + AsStr(resp.error))
            Toast(m.top, "Could not load captions")
            return
        end if
        ' A late response for a track the viewer has since turned off or changed.
        if m.subKey = "" then return
        ' 202 means "extracting, ask again": the server answers within 2s with an
        ' EMPTY WebVTT and Retry-After 3 rather than holding a worker thread, and it
        ' only begins the extraction pass 12s after the opening segment is out. A 202
        ' is inside 2xx, so this used to count as success, parse zero cues, say
        ' "Captions were empty" and never ask again - captions simply never appeared.
        if resp.status = 202
            scheduleVttRetry()
            return
        end if
        body = ""
        if resp.body <> invalid then body = AsStr(resp.body)
        m.cues = parseVtt(body)
        m.cueIdx = -1
        FocusLog("vtt cues=" + AsStr(m.cues.Count()) + " sub=" + AsStr(m.subKey))
        if m.cues.Count() = 0
            ' 200 with no cues is a genuinely empty track, not a pending one.
            Toast(m.top, "Captions were empty")
        else
            m.vttTries = 0
        end if
        updateCueOverlay()
    end if
end sub

function containerOkForDirect() as Boolean
    path = ""
    if m.item <> invalid
        path = FirstNonEmpty(m.item.path, m.item.filename, "")
    end if
    ext = FileExt(path)
    ' Roku Video plays MP4/M4V (and sometimes MOV) over HTTP; not Matroska or WebM.
    if ext = ".mp4" or ext = ".m4v" then return true
    mime = ""
    if m.pb <> invalid then mime = AsStr(m.pb.mime)
    if mime.Instr("mp4") >= 0 or mime.Instr("m4v") >= 0 then return true
    return false
end function

sub startBest()
    ' Prefer direct (when the container is one Roku can open), then remux, then transcode.
    if canTry("direct") and m.pb <> invalid and (m.pb.direct = true or m.pb.direct_maybe = true) and containerOkForDirect() and m.burn = 0
        startMode("direct")
        return
    end if
    if RemuxEnabled() and canTry("remux") and m.pb <> invalid and m.pb.remux = true and m.burn = 0
        startMode("remux")
        return
    end if
    startMode("transcode")
end sub

function canTry(mode as String) as Boolean
    if m.tried[mode] = true then return false
    return true
end function

' Highest profile the device can actually display. The server lists profiles
' DESCENDING (1080p, 720p, 480p, 360p) and this used to take the LAST entry, so it
' always picked 360p - the opposite of what the comment claimed.
function pickProfile() as String
    if m.forcedProfile <> invalid and m.forcedProfile <> "" then return m.forcedProfile
    if m.pb = invalid then return "1080p"
    all = profileList()
    if all.Count() = 0 then return "1080p"
    capH = 1080
    if m.global.caps <> invalid and AsInt(m.global.caps.maxh) > 0 then capH = AsInt(m.global.caps.maxh)
    best = ""
    bestH = 0
    for each p in all
        h = ProfileHeight(p)
        if h > 0 and h <= capH and h > bestH
            bestH = h
            best = p
        end if
    end for
    ' Nothing fits (a very small cap): fall back to the smallest offered.
    if best = ""
        smallest = ""
        smallH = 999999
        for each p in all
            h = ProfileHeight(p)
            if h > 0 and h < smallH
                smallH = h
                smallest = p
            end if
        end for
        best = smallest
    end if
    if best = "" then best = "1080p"
    return best
end function

' Server profiles, highest first, de-duplicated across hires and profiles.
function profileList() as Object
    out = []
    seen = {}
    for each key in ["hires", "profiles"]
        arr = m.pb[key]
        if type(arr) = "roArray"
            for each p in arr
                nm = AsStr(p)
                if nm <> "" and seen[nm] = invalid
                    seen[nm] = true
                    out.Push(nm)
                end if
            end for
        end if
    end for
    return out
end function

sub startMode(mode as String)
    if m.restarting = true and m.restartPos > 5 then m.position = m.restartPos
    m.mode = mode
    ' Direct play and remux start almost immediately; a transcode may have to encode
    ' from the seek point first. Seeking in makes that worse, so allow more time.
    if mode = "transcode"
        d = 30
        if m.position > 60 then d = 45
        m.startWatch.duration = d
    else
        m.startWatch.duration = 12
    end if
    m.tried[mode] = true
    m.stalls = 0
    m.stallClock = CreateObject("roTimespan")
    m.startWatch.control = "stop"
    url = ""
    fmt = "hls"
    base = m.global.serverUrl
    tok = m.global.session
    id = AsStr(AsInt(m.item.id))
    auth = AuthQuery(tok)
    caps = m.global.capsQuery
    ' MS-105: the server logged `player=-` for these sessions, so it could not tie
    ' the stream to this device (one transcode per player-session, and the Activity
    ' row). Send the same id the play-on listener registers with.
    auth = auth + "&player=" + PlayOnDeviceId()
    if mode = "direct"
        url = AppendQuery(JoinUrl(base, "/api/items/" + id + "/file"), auth)
        fmt = "mp4"
        m.waitLabel.text = "Starting direct play - waiting for the first picture..."
    else if mode = "remux"
        url = JoinUrl(base, "/api/items/" + id + "/hls/remux/index.m3u8")
        url = AppendQuery(url, caps + "&" + auth + "&audio=" + AsStr(m.audio) + startQuery())
        fmt = "hls"
        m.waitLabel.text = "Starting remux..."
    else
        profile = pickProfile()
        url = JoinUrl(base, "/api/items/" + id + "/hls/" + profile + "/index.m3u8")
        extra = caps + "&" + auth + "&audio=" + AsStr(m.audio) + startQuery()
        if m.burn > 0 then extra = extra + "&burn=" + AsStr(m.burn)
        url = AppendQuery(url, extra)
        fmt = "hls"
        m.waitLabel.text = "Starting transcode - " + profile + "..."
    end if
    playUrl(url, fmt)
end sub

' The HLS playlist starts at floor(position / seg) * seg, not at the resume
' second. Using the resume time as offset_ms made captions early when ffmpeg
' also landed on an earlier keyframe.
function hlsStartSeconds() as Float
    if m.position <= 5 then return 0
    seg = 6
    if m.pb <> invalid and AsInt(m.pb.seg) > 0 then seg = AsInt(m.pb.seg)
    idx = Int(m.position / seg)
    if idx < 0 then idx = 0
    return idx * seg
end function

function startQuery() as String
    seg = 6
    if m.pb <> invalid and AsInt(m.pb.seg) > 0 then seg = AsInt(m.pb.seg)
    if m.position <= 5 then return ""
    idx = Int(m.position / seg)
    if idx < 0 then idx = 0
    return "&start=" + AsStr(idx)
end function

sub playUrl(url as String, fmt as String)
    FocusLog("play mode=" + AsStr(m.mode) + " pos=" + AsStr(Int(m.position)) + " sub=" + AsStr(m.subKey) + " burn=" + AsStr(m.burn))
    content = CreateObject("roSGNode", "ContentNode")
    content.url = url
    content.streamFormat = fmt
    content.title = ItemTitle(m.item)
    ' HLS already seeks with &start= in the playlist URL. Setting PlayStart as well
    ' made the player request a second start at twice the resume point (start=1093
    ' then start=2186 when resuming at 2186s with 2s segments). Use PlayStart only
    ' for direct play, where the file URL has no start query.
    m.streamBase = 0
    if fmt = "hls" and m.position > 5
        m.streamBase = hlsStartSeconds()
    else if m.position > 5
        content.PlayStart = Int(m.position)
    end if
    tok = m.global.session
    ua = UserAgent()
    headers = {
        Cookie: "ms_session=" + tok,
        Authorization: "Bearer " + tok,
        "X-Movinite-Session": tok,
        "User-Agent": ua
    }
    content.addField("HttpHeaders", "assocarray", false)
    content.HttpHeaders = headers
    content.HttpCertificatesFile = "common:/certs/ca-bundle.crt"
    ' Do not set content.SubtitleConfig on HLS. On this firmware the Video
    ' node then reports "reader pick stream error: HTTP err" and the picture
    ' goes black. Text sidecars are painted by the in-app overlay instead.
    setCaptionMode(false)
    m.sawPlaying = false
    m.posAtPlay = -1
    m.playStartFrac = invalid
    m.bufferFrac = invalid
    showWait(m.waitLabel.text, true)
    startPlayStartPoll()
    m.video.content = content
    m.video.control = "play"
    m.video.SetFocus(true)
    m.startWatch.control = "start"
    m.progTimer.control = "start"
    loadSidecarVtt()
end sub

sub onState()
    st = m.video.state
    if st = "playing"
        if m.reportedPlaying <> true
            m.reportedPlaying = true
            m.top.playState = "playing"
        end if
        m.restarting = false
        m.subFailed = false
        m.startRetries = 0
        m.shareTries = 0
        m.shareProbed = false
        m.sawPlaying = true
        if m.posAtPlay < 0 then m.posAtPlay = AsFloat(m.video.position)
        maybeHideWhenFramed()
        if not m.hud.visible then flashHud()
    else if st = "finished"
        m.position = m.duration
        reportProgress(true)
        closePlayer()
    else if st = "error"
        onPlayError()
    else if st = "buffering"
        if m.sawPlaying = true
            showWait("", false)
            noteStall()
        end if
    end if
end sub

' Direct Play and remux both ship the ORIGINAL bitrate down a single connection, and
' a single connection to this server sustains only about 9 Mbit/s (42 Mbit/s spread
' over six, so it is per-connection, not the link). A 1080p rip is often more than
' that, which shows up as the picture starting and then stalling every few seconds.
' The start watchdog never caught this: it only covers the first picture.
'
' A transcode is bitrate-capped and segmented, so it holds up where the original
' cannot. Three stalls inside the first 90s of playback is the trigger - enough to
' ride out one hiccup, few enough to act before the viewer gives up.
sub noteStall()
    if m.restarting = true then return
    if m.stallClock = invalid then return
    m.stalls = m.stalls + 1
    FocusLog("stall " + AsStr(m.stalls) + " in " + m.mode + " at " + AsStr(Int(m.position)) + "s")
    if m.stalls < 3 then return

    ' A transcode that cannot keep up needs a SMALLER profile, not another mode.
    ' MS-105: a play-on start on a 4K set asked for 2160p, which the server
    ' produced at 12.1 Mbit/s - a single connection to this server sustains about
    ' 9 Mbit/s, so the buffer drained and playback died after about six minutes with
    ' nothing wrong on the server side. The old guard returned early for transcode
    ' and only looked at the first 90s, so neither applied.
    if m.mode = "transcode"
        lower = nextProfileDown(pickProfile())
        if lower = ""
            FocusLog("stalling at the lowest profile; nothing left to step down to")
            m.stalls = 0
            m.stallClock = CreateObject("roTimespan")
            return
        end if
        FocusLog("transcode stalling - stepping down to " + lower)
        Toast(m.top, "Connection cannot keep up - dropping to " + lower)
        m.forcedProfile = lower
        restartStream("transcode")
        return
    end if

    if m.mode <> "direct" and m.mode <> "remux" then return
    ' Direct Play and remux carry the original bitrate and cannot be stepped down,
    ' so for those the answer is still to switch to a transcode. Keep the 90s window
    ' there: a file that plays for ten minutes and then hiccups is not the same fault.
    if m.stallClock.TotalMilliseconds() > 90000 then return
    FocusLog("too many stalls in " + m.mode + " - switching to transcoding")
    Toast(m.top, "Connection cannot keep up - switching to transcoding")
    ' No need to mark direct/remux as tried: restartStream() clears m.tried, and the
    ' mode is named explicitly here. If the transcode then fails, fallback() from
    ' "transcode" reports the error rather than looping back to the mode that stalled.
    restartStream("transcode")
end sub

sub onPosition()
    p = AsFloat(m.video.position)
    ' A restart drives the node's position back to 0. Ignore that until the new
    ' stream is actually running, or the saved position is lost and playback
    ' resumes from the beginning.
    if m.restarting = true and p <= 1 then return
    ' Mid-title HLS starts the Video node at 0. If the node reports a time before
    ' the resume point, treat it as stream-relative and add the title-time base.
    ' If it already reports title time (p >= streamBase), use it as-is.
    if m.streamBase > 0 and p < m.streamBase - 2
        m.position = p + m.streamBase
    else
        m.position = p
    end if
    updateHud()
    updateCueOverlay()
    maybeHideWhenFramed()
end sub

sub onDuration()
    d = AsFloat(m.video.duration)
    ' Mid-title HLS often reports the remaining length, not the title length.
    ' Keep the item duration in that case so progress is not saved as remaining.
    if d > 0
        keepTitle = false
        if m.streamBase > 0 and m.duration > 0 and d < m.duration - 5 then keepTitle = true
        if keepTitle = false then m.duration = d
    end if
    updateHud()
end sub

sub onError()
    onPlayError()
end sub

sub logPlayError()
    e = m.video.errorCode
    FocusLog("video ERROR code=" + AsStr(e) + " msg=" + AsStr(m.video.errorMsg) + " str=" + AsStr(m.video.errorStr))
end sub

sub onPlayError()
    logPlayError()
    m.startWatch.control = "stop"
    if m.closing then return
    if recoverFromSubtitleFailure() then return
    fallback("Playback error")
end sub

sub onStartTimeout()
    if m.closing then return
    st = m.video.state
    if st = "playing" then return
    if recoverFromSubtitleFailure() then return
    ' Still buffering with no error means the server is producing segments, just
    ' slowly. Give it one more window rather than tearing the stream down.
    if st = "buffering" and m.mode = "transcode" and m.startRetries < 1
        m.startRetries = m.startRetries + 1
        m.waitLabel.text = "Still preparing this title - the server is encoding from here..."
        m.startWatch.control = "stop"
        m.startWatch.control = "start"
        return
    end if
    fallback("No picture yet")
end sub

' Attaching a WebVTT sidecar to an HLS stream fails on this device - the Video node
' reports "reader pick stream error: HTTP err" and the stream never starts. Rather
' than drop the viewer back to Details, drop the captions and keep playing.
function recoverFromSubtitleFailure() as Boolean
    if m.subKey = "" or m.burn > 0 then return false
    if m.subFailed = true then return false
    m.subFailed = true
    FocusLog("subtitle sidecar failed - retrying without captions")
    m.subKey = ""
    m.subKind = ""
    setCaptionMode(false)
    Toast(m.top, "Captions unavailable for this stream - resuming without them")
    m.restartPos = m.position
    m.restarting = true
    m.tried = {}
    startMode(m.mode)
    return true
end function

sub fallback(reason as String)
    ' Stop the current attempt, then pick the next mode.
    m.video.control = "stop"
    ' 1.0.23: before trying another mode, find out whether the share itself is the
    ' problem - every mode would fail the same way. Once per attempt.
    ' A probe already in flight picks the next mode when it answers; a second
    ' failure report meanwhile must not skip a mode.
    if m.shareProbeBusy = true then return
    if m.shareProbed <> true
        probeShare("fallback", reason)
        return
    end if
    nextMode = ""
    if m.mode = "direct"
        if RemuxEnabled() and canTry("remux") and m.pb <> invalid and m.pb.remux = true and m.burn = 0
            nextMode = "remux"
        else
            nextMode = "transcode"
        end if
    else if m.mode = "remux"
        nextMode = "transcode"
    else
        showWait(FirstNonEmpty(reason, "Playback failed"), true)
        if m.reportedPlaying <> true
            m.reportedPlaying = true
            m.top.playState = "failed: " + FirstNonEmpty(reason, "Playback failed")
        end if
        return
    end if
    if nextMode = "transcode"
        showWait("Switching to transcoding (no picture yet)", true)
        Toast(m.top, "Switching to transcoding (no picture yet)")
    else
        showWait("Trying another way to play...", true)
    end if
    startMode(nextMode)
end sub

' Asks the server for one byte of the file. The Video node cannot show why a
' playlist or file request failed, so this is how the 503 and its sentence are
' read. One byte of a healthy file costs nothing; a share that is not answering
' is refused at once by the server (2.9.4) with Retry-After.
sub probeShare(andThen as String, reason as String)
    if m.closing then return
    m.shareProbed = true
    m.probeThen = andThen
    m.pendingReason = reason
    if m.item = invalid or AsInt(m.item.id) <= 0 or m.shareProbeBusy = true
        afterShareProbe()
        return
    end if
    m.shareProbeBusy = true
    m.startWatch.control = "stop"
    task = createObject("roSGNode", "HttpTask")
    m.shareProbeTask = task
    task.observeField("response", "onShareProbe")
    task.request = {
        method: "GET",
        url: JoinUrl(m.global.serverUrl, "/api/items/" + AsStr(AsInt(m.item.id)) + "/file"),
        token: m.global.session,
        headers: { "Range": "bytes=0-0" },
        id: "share-probe",
        timeout: 6000
    }
    task.control = "RUN"
end sub

sub onShareProbe(event as Object)
    m.shareProbeBusy = false
    if m.closing then return
    resp = invalid
    if event <> invalid then resp = event.GetData()
    if resp = invalid and m.shareProbeTask <> invalid then resp = m.shareProbeTask.response
    m.shareProbeTask = invalid
    if resp <> invalid
        FocusLog("share probe status=" + AsStr(resp.status) + " retry=" + AsStr(resp.retryAfter))
        if resp.status = 503
            shareDown(AsStr(resp.error), AsInt(resp.retryAfter))
            return
        end if
        ' Asked up front because the server reported the share down, and the file
        ' really is not there: say so instead of starting a stream that cannot play.
        if m.probeThen = "start" and resp.status = 404
            m.video.control = "stop"
            stopPlayStartPoll()
            showWait(FirstNonEmpty(resp.error, "This title's share is offline right now."), true)
            return
        end if
    end if
    afterShareProbe()
end sub

sub afterShareProbe()
    andThen = m.probeThen
    m.probeThen = ""
    if andThen = "start"
        startBest()
    else if andThen = "fallback"
        fallback(AsStr(m.pendingReason))
    end if
end sub

' Shows the server's sentence and tries again when the server said to, rather
' than at once. Gives up after a few rounds so the screen never loops for ever.
sub shareDown(msg as String, retryAfter as Integer)
    m.video.control = "stop"
    m.startWatch.control = "stop"
    stopPlayStartPoll()
    if msg = "" then msg = "The share that holds this title is not answering right now."
    secs = retryAfter
    if secs < 5 then secs = 30
    if secs > 120 then secs = 120
    m.shareTries = m.shareTries + 1
    if m.shareTries > 6
        showWait(msg + chr(10) + "Still not answering. Press Back and try again later.", true)
        return
    end if
    showWait(msg + chr(10) + "Trying again in " + AsStr(secs) + " seconds. Press Back to stop.", true)
    m.shareTimer.control = "stop"
    m.shareTimer.duration = secs
    m.shareTimer.control = "start"
end sub

sub onShareRetry()
    if m.closing then return
    FocusLog("share retry " + AsStr(m.shareTries))
    m.shareProbed = false
    m.tried = {}
    m.startRetries = 0
    loadDetail()
end sub

sub onProgressTick()
    if m.video.state = "playing" then reportProgress(false)
end sub

sub reportProgress(ended as Boolean)
    if m.item = invalid or AsInt(m.item.id) = 0 then return
    body = { position: m.position, duration: m.duration }
    if ended then body.ended = true
    Api(m.top, { method: "POST", path: "/api/items/" + AsStr(AsInt(m.item.id)) + "/progress", body: body, id: "progress" })
end sub

sub stopTranscode()
    if m.item = invalid or AsInt(m.item.id) = 0 then return
    if m.mode = "direct" then return
    Api(m.top, { method: "POST", path: "/api/items/" + AsStr(AsInt(m.item.id)) + "/stop", body: {}, id: "stop" })
end sub

' Highlights whichever control the remote is currently acting on.
sub paintHud()
    onChips = (m.hudZone = "chips")
    if m.tPlayBg <> invalid
        if onChips then m.tPlayBg.blendColor = "0xFFFFFF8C" else m.tPlayBg.blendColor = "0xFFFFFFFF"
    end if
    if m.chipCapBg <> invalid
        sel = (onChips and m.chipIdx = 0)
        if sel then m.chipCapBg.blendColor = "0xFFFFFFFF" else m.chipCapBg.blendColor = "0x232833C8"
        if sel then m.chipCapL.color = "0x0F1115FF" else m.chipCapL.color = "0xE6E9EFFF"
    end if
    if m.chipQBg <> invalid
        sel = (onChips and m.chipIdx = 1)
        if sel then m.chipQBg.blendColor = "0xFFFFFFFF" else m.chipQBg.blendColor = "0x232833C8"
        if sel then m.chipQL.color = "0x0F1115FF" else m.chipQL.color = "0xE6E9EFFF"
    end if
    if m.tPlay <> invalid
        if m.paused = true then m.tPlay.uri = "pkg:/images/player/play.png" else m.tPlay.uri = "pkg:/images/player/pause.png"
    end if
end sub

sub flashHud()
    updateHud()
    m.hud.visible = true
    m.hudTimer.control = "stop"
    m.hudTimer.control = "start"
end sub

sub onHudHide()
    m.hud.visible = false
    m.hudZone = "transport"
end sub

sub updateHud()
    if m.hudTitleN <> invalid
        t = ItemTitle(m.item)
        ' Only re-fit when the title actually changes: updateHud() runs on every
        ' position tick. One line here - the meta row sits 52px below - so a long
        ' title shrinks rather than wrapping, but it is never cut off.
        if t <> m.hudTitleFitted
            FitTitleLabels([m.hudTitleN], t, 1300, 1, [40, 36, 32, 29, 26], "NotoSans-SemiBold.ttf")
            m.hudTitleFitted = t
        end if
    end if
    if m.hudMeta <> invalid
        bits = []
        p = pickProfile()
        if p <> "" then bits.Push(p)
        if m.mode = "direct" then bits.Push("Direct Play")
        if m.mode = "remux" then bits.Push("Remux")
        if m.mode = "transcode" then bits.Push("Transcoding")
        m.hudMeta.text = JoinSep(bits, "   -   ")
    end if
    m.hudTime.text = FormatClock(m.position)
    if m.hudLeft <> invalid
        if m.duration > 0
            m.hudLeft.text = "-" + FormatClock(m.duration - m.position)
        else
            m.hudLeft.text = ""
        end if
    end if
    if m.duration > 0
        w = 1728.0 * m.position / m.duration
        if w < 1 then w = 1
        if w > 1728 then w = 1728
        m.barFg.width = w
        if m.barKnob <> invalid then m.barKnob.translation = [85 + w, 941]
    end if
    paintHud()
end sub

sub hideStockBars()
    ' enableUI = false already suppresses the stock transport UI, including the
    ' retrieve/buffer bars. `bufferingBarOpacity` / `retrievingBarOpacity` are not
    ' Video fields - setting them logged "Tried to set nonexistent field ..." on
    ' every player open and did nothing. The real fields are `bufferingBar` and
    ' `retrievingBar`, which take a NODE to draw in place of the default; assigning
    ' an empty Group is the supported way to blank them if a firmware ever ignores
    ' enableUI.
    m.video.enableUI = false
end sub

sub showWait(msg as String, useScrim as Boolean)
    if m.waitLabel <> invalid then m.waitLabel.text = msg
    if m.waitScrim <> invalid then m.waitScrim.visible = useScrim
    if m.wait <> invalid then m.wait.visible = true
    updateRing()
end sub

sub hideWait(force as Boolean)
    if force <> true and m.sawPlaying <> true then return
    if m.wait <> invalid then m.wait.visible = false
    if m.ringSpinAnim <> invalid then m.ringSpinAnim.control = "stop"
    m.startWatch.control = "stop"
    stopPlayStartPoll()
end sub

sub maybeHideWhenFramed()
    if m.video = invalid then return
    if m.video.state <> "playing" then return
    p = AsFloat(m.video.position)
    if m.posAtPlay < 0
        m.posAtPlay = p
        return
    end if
    if p > m.posAtPlay + 0.05
        hideWait(true)
    end if
end sub

sub startPlayStartPoll()
    if m.ringPoll <> invalid then m.ringPoll.control = "start"
    requestPlayStart()
end sub

sub stopPlayStartPoll()
    if m.ringPoll <> invalid then m.ringPoll.control = "stop"
    m.playStartBusy = false
end sub

sub onRingPoll()
    if m.wait = invalid or m.wait.visible <> true then
        stopPlayStartPoll()
        return
    end if
    requestPlayStart()
end sub

sub requestPlayStart()
    if m.playStartBusy = true then return
    if m.item = invalid or AsInt(m.item.id) = 0 then return
    if m.global = invalid or m.global.serverUrl = invalid then return
    m.playStartBusy = true
    task = createObject("roSGNode", "HttpTask")
    ' Keep a reference so the task is not collected mid-request.
    m.playStartTask = task
    task.observeField("response", "onPlayStartHttp")
    path = "/api/items/" + AsStr(AsInt(m.item.id)) + "/play-start"
    task.request = {
        method: "GET",
        url: JoinUrl(m.global.serverUrl, path),
        token: m.global.session,
        id: "play-start",
        timeout: 4000
    }
    task.control = "RUN"
end sub

sub onPlayStartHttp(event as Object)
    m.playStartBusy = false
    resp = invalid
    if event <> invalid then resp = event.GetData()
    if resp = invalid and m.playStartTask <> invalid then resp = m.playStartTask.response
    if resp = invalid or resp.ok <> true then return
    if type(resp.json) <> "roAssociativeArray" then return
    need = AsInt(resp.json.need)
    ready = AsInt(resp.json.ready)
    if need <= 0 then return
    r = ready / need
    if r > 1 then r = 1
    if r < 0 then r = 0
    m.playStartFrac = r
    updateRing()
end sub

sub onBufferingStatus()
    st = m.video.bufferingStatus
    if type(st) <> "roAssociativeArray" then return
    pct = st.percentage
    if pct = invalid then return
    val = AsFloat(pct)
    if val > 1 then val = val / 100
    if val < 0 then val = 0
    if val > 1 then val = 1
    m.bufferFrac = val
    updateRing()
end sub

sub updateRing()
    frac = invalid
    if m.bufferFrac <> invalid then frac = m.bufferFrac
    if m.playStartFrac <> invalid
        if frac = invalid or m.playStartFrac > frac then frac = m.playStartFrac
    end if
    setRingProgress(frac)
end sub

sub setRingProgress(frac as Dynamic)
    if frac = invalid
        if m.ringFill <> invalid then m.ringFill.visible = false
        if m.ringSpin <> invalid then m.ringSpin.visible = true
        if m.ringSpinAnim <> invalid then m.ringSpinAnim.control = "start"
        return
    end if
    if m.ringSpinAnim <> invalid then m.ringSpinAnim.control = "stop"
    if m.ringSpin <> invalid then m.ringSpin.visible = false
    if m.ringFill = invalid then return
    m.ringFill.visible = true
    ' Floor to a 5% step so a 4% ready value is not drawn as 5%.
    ringStep = Int(frac * 20)
    if ringStep < 0 then ringStep = 0
    if ringStep > 20 then ringStep = 20
    pct = ringStep * 5
    name = AsStr(pct)
    if pct < 10 then name = "0" + name
    m.ringFill.uri = "pkg:/images/ring/fill-" + name + ".png"
end sub

' Release the decoder and stop everything, but do not navigate: the caller is about
' to remove this screen and put another player in its place.
sub onTeardown()
    if m.top.teardown <> true then return
    FocusLog("player teardown: releasing the decoder")
    m.closing = true
    if m.startWatch <> invalid then m.startWatch.control = "stop"
    if m.progTimer <> invalid then m.progTimer.control = "stop"
    if m.restartTimer <> invalid then m.restartTimer.control = "stop"
    if m.hudTimer <> invalid then m.hudTimer.control = "stop"
    if m.cueTimer <> invalid
        m.cueTimer.control = "stop"
        m.cueTicking = false
    end if
    if m.vttTimer <> invalid then m.vttTimer.control = "stop"
    stopPlayStartPoll()
    reportProgress(false)
    stopTranscode()
    if m.video <> invalid
        m.video.control = "stop"
        m.video.content = invalid
    end if
end sub

sub closePlayer()
    m.cues = []
    hideCueOverlay()
    if m.cueTimer <> invalid
        m.cueTimer.control = "stop"
        m.cueTicking = false
    end if
    if m.vttTimer <> invalid then m.vttTimer.control = "stop"
    if m.shareTimer <> invalid then m.shareTimer.control = "stop"
    stopPlayStartPoll()
    hideWait(true)
    if m.closing then return
    m.closing = true
    m.startWatch.control = "stop"
    m.progTimer.control = "stop"
    reportProgress(false)
    stopTranscode()
    m.video.control = "stop"
    Nav(m.top, { action: "back" })
end sub

sub togglePause()
    if m.video.state = "paused"
        m.video.control = "resume"
        m.paused = false
    else
        m.video.control = "pause"
        m.paused = true
    end if
    flashHud()
    paintHud()
end sub

sub seekBy(delta as Integer)
    p = m.position + delta
    if p < 0 then p = 0
    if m.duration > 0 and p > m.duration then p = m.duration
    ' Mid-title HLS uses a stream-relative Video clock; seek inside that clock.
    if m.streamBase > 0 and AsFloat(m.video.position) < m.streamBase - 2
        m.video.seek = p - m.streamBase
    else
        m.video.seek = p
    end if
    m.position = p
    flashHud()
end sub

' Restart the stream (caption or quality change) without losing the playback position
' and without closing off the fallback modes.
' Restart the stream (caption or quality change) without losing the position.
'
' keepSession = true when the stream URL is unchanged - a text-subtitle switch only
' alters content.SubtitleConfig, so the server already has the right segments and
' tearing the transcode down just forces a cold re-encode from the seek point. That
' was the long "Buffering... / Still preparing this title" wait after every change.
' Restart the stream (caption or quality change) without losing the position.
'
' keepSession = true when the stream URL is unchanged - a text-subtitle switch only
' alters content.SubtitleConfig, so the server already has the right segments and
' tearing the transcode down just forces a cold re-encode from the seek point.
sub restartStream(mode as String, keepSession = false as Boolean)
    m.restartPos = m.position
    m.restarting = true
    m.startRetries = 0
    m.video.control = "stop"
    ' Drop the old content too, so the node is genuinely idle before we re-arm it.
    m.video.content = invalid
    if not keepSession
        ' A different profile needs a different encode. The server transcodes one at
        ' a time, so the old session must go or the new one queues behind it.
        stopTranscode()
    end if
    ' Leave m.tried empty so the start watchdog can still fall back to another mode.
    m.tried = {}
    if m.position > 5 then m.position = m.restartPos
    m.sawPlaying = false
    m.posAtPlay = -1
    m.playStartFrac = invalid
    m.bufferFrac = invalid
    showWait("Switching...", true)
    ' Deferred by a tick: see the note on m.restartTimer in init().
    m.pendingMode = mode
    m.restartTimer.control = "stop"
    m.restartTimer.control = "start"
end sub

sub onRestartTimer()
    mode = m.pendingMode
    m.pendingMode = invalid
    if mode = invalid then return
    if m.restartPos > 5 then m.position = m.restartPos
    if mode = ""
        startBest()
    else
        startMode(mode)
    end if
end sub

sub openQuality()
    if m.qMenu = invalid or m.pb = invalid then return
    all = profileList()
    if all.Count() = 0
        Toast(m.top, "This title has no quality options")
        flashHud()
        return
    end if
    m.qOptions = all
    content = CreateObject("roSGNode", "ContentNode")
    auto = content.CreateChild("ContentNode")
    auto.title = "Auto  (" + pickProfileAuto() + ")"
    sel = 0
    i = 0
    while i < all.Count()
        c = content.CreateChild("ContentNode")
        c.title = all[i]
        if AsStr(m.forcedProfile) = all[i] then sel = i + 1
        i = i + 1
    end while
    m.qList.content = content
    m.qList.jumpToItem = sel
    m.qMenu.visible = true
    m.qList.SetFocus(true)
end sub

sub closeQuality()
    if m.qMenu = invalid then return
    m.qMenu.visible = false
    if m.video <> invalid then m.video.SetFocus(true)
end sub

sub onQualitySelected()
    idx = m.qList.itemSelected
    closeQuality()
    if idx = invalid then return
    i = AsInt(idx)
    if i <= 0
        m.forcedProfile = ""
        Toast(m.top, "Quality  Auto")
    else
        if i - 1 >= m.qOptions.Count() then return
        m.forcedProfile = m.qOptions[i - 1]
        Toast(m.top, "Quality  " + m.forcedProfile)
    end if
    ' A new profile is a new encode, so the old session has to be stopped.
    restartStream("transcode", false)
end sub

' pickProfile() honours a manual override; this is what Auto would choose.
' The next smaller profile the server offers, or "" at the bottom.
function nextProfileDown(current as String) as String
    curH = ProfileHeight(current)
    if curH <= 0 then return ""
    best = ""
    bestH = 0
    for each p in profileList()
        h = ProfileHeight(p)
        if h > 0 and h < curH and h > bestH
            bestH = h
            best = p
        end if
    end for
    return best
end function

function pickProfileAuto() as String
    saved = m.forcedProfile
    m.forcedProfile = ""
    p = pickProfile()
    m.forcedProfile = saved
    return p
end function

sub openCaptions()
    if m.capMenu = invalid then return
    if m.pb = invalid or type(m.pb.subtitles) <> "roArray" or m.pb.subtitles.Count() = 0
        Toast(m.top, "No captions on this title")
        flashHud()
        return
    end if
    subs = m.pb.subtitles
    content = CreateObject("roSGNode", "ContentNode")
    ' English only. A 4K rip can carry 40 tracks and only one of them is ever wanted,
    ' so the rest are hidden. m.capMap maps a row back to its index in m.pb.subtitles,
    ' because the row number is no longer the track number.
    m.capMap = []
    i = 0
    while i < subs.Count()
        if IsEnglishTrack(subs[i]) then m.capMap.Push(i)
        i = i + 1
    end while
    ' A title with no English track still has to be usable, so fall back to all of
    ' them rather than showing an empty menu.
    englishOnly = (m.capMap.Count() > 0)
    if not englishOnly
        i = 0
        while i < subs.Count()
            m.capMap.Push(i)
            i = i + 1
        end while
    end if
    sel = 0
    i = 0
    while i < m.capMap.Count()
        si = m.capMap[i]
        c = content.CreateChild("ContentNode")
        label = FirstNonEmpty(subs[si].label, FirstNonEmpty(AsStr(subs[si].lang), "Track " + AsStr(si + 1)))
        if subs[si].burn = true then label = label + "   (burn-in)"
        c.title = label
        if AsStr(subs[si].key) = m.subKey then sel = i
        i = i + 1
    end while
    offN = content.CreateChild("ContentNode")
    offN.title = "Off"
    if m.subKey = "" then sel = i
    if m.capTitle <> invalid
        if englishOnly
            m.capTitle.text = "Captions"
        else
            m.capTitle.text = "Captions    (no English track)"
        end if
    end if
    m.capList.content = content
    m.capList.jumpToItem = sel
    m.capMenu.visible = true
    m.capList.SetFocus(true)
end sub

sub closeCaptions()
    if m.capMenu = invalid then return
    m.capMenu.visible = false
    if m.video <> invalid then m.video.SetFocus(true)
end sub

sub onCapSelected()
    idx = m.capList.itemSelected
    if idx = invalid then return
    i = AsInt(idx)
    closeCaptions()
    if type(m.capMap) <> "roArray" or i < 0 or i >= m.capMap.Count()
        applySubtitle(-1)     ' the row after the tracks is Off
        return
    end if
    applySubtitle(m.capMap[i])
end sub

' index -1 turns captions off; otherwise an index into m.pb.subtitles
sub applySubtitle(i as Integer)
    if m.pb = invalid or type(m.pb.subtitles) <> "roArray" then return
    subs = m.pb.subtitles
    wasBurn = (m.burn > 0)
    if i < 0 or i >= subs.Count()
        m.subKey = ""
        m.subKind = ""
        m.burn = 0
        setCaptionMode(false)
        Toast(m.top, "Captions off")
        if wasBurn
            ' Burn-in was baked into the video, so the encode really must change.
            restartStream("")
        else
            attachTextSidecar()
        end if
        return
    end if
    s = subs[i]
    m.subKey = AsStr(s.key)
    m.subKind = AsStr(s.kind)
    label = FirstNonEmpty(s.label, "Captions")
    if s.burn = true
        idx = 0
        k = m.subKey
        if k.Left(1) = "s" then idx = AsInt(k.Mid(1))
        m.burn = idx
        if m.burn <= 0 then m.burn = 1
        setCaptionMode(false)
        Toast(m.top, "Burning in  " + label)
        restartStream("transcode", false)
    else
        ' Text / sidecar: attach WebVTT only. Do not restart the transcode (that
        ' was showing "Starting transcode - 2160p..." and is not a burn-in).
        m.burn = 0
        setCaptionMode(true)
        Toast(m.top, "Captions  " + label)
        if wasBurn
            restartStream(m.mode, false)
        else
            attachTextSidecar()
        end if
    end if
end sub


' Fetch the sidecar with the session headers and paint it ourselves. Never
' assign content.SubtitleConfig while HLS is playing (or at start): that is
' what turned the picture black when "eng" was selected in 1.0.2.
sub attachTextSidecar()
    m.vttTries = 0
    loadSidecarVtt()
end sub

' The extraction pass runs in the background on the server and waits 12s for the
' opening encode before it starts, so the first few asks will be 202. Keep asking on
' the server's own Retry-After cadence, but stop well short of nagging forever.
sub scheduleVttRetry()
    if m.subKey = "" or m.subKind = "image" or m.burn > 0 then return
    m.vttTries = m.vttTries + 1
    if m.vttTries = 1 then Toast(m.top, "Preparing captions...")
    if m.vttTries > 30
        FocusLog("vtt still pending after " + AsStr(m.vttTries) + " tries - giving up")
        Toast(m.top, "Captions are still being prepared - try again shortly")
        return
    end if
    FocusLog("vtt pending (202), retry " + AsStr(m.vttTries) + " for " + m.subKey)
    m.vttTimer.control = "stop"
    m.vttTimer.control = "start"
end sub

sub onVttRetry()
    if m.subKey = "" or m.subKind = "image" or m.burn > 0 then return
    loadSidecarVtt()
end sub

sub loadSidecarVtt()
    if m.subKey = "" or m.subKind = "image" or m.burn > 0
        m.cues = []
        m.cueIdx = -1
        hideCueOverlay()
        return
    end if
    if m.item = invalid or AsInt(m.item.id) = 0 then return
    ' Title-time VTT. Delay and the mid-title stream clock are applied in
    ' updateCueOverlay, so a timing nudge does not need another fetch.
    path = "/api/items/" + AsStr(AsInt(m.item.id)) + "/subs/" + m.subKey + ".vtt"
    FocusLog("fetch vtt " + path)
    Api(m.top, { method: "GET", path: path, id: "vtt" })
end sub

function parseVttTime(s as String) as Float
    raw = s.Trim().Replace(",", ".")
    ' Drop a trailing cue setting (position, align, etc.). Instr is 0-based, so
    ' the index it returns is already the length of the part before the space;
    ' Left(sp - 1) cut one character too few and clipped the last digit of the
    ' timestamp ("00:01:02 line:90%" parsed as 00:01:0 = 60s, not 62s).
    sp = raw.Instr(" ")
    if sp >= 0 then raw = raw.Left(sp)
    parts = raw.Split(":")
    if parts.Count() = 3
        return AsInt(parts[0]) * 3600 + AsInt(parts[1]) * 60 + Val(parts[2])
    else if parts.Count() = 2
        return AsInt(parts[0]) * 60 + Val(parts[1])
    end if
    return 0
end function

function stripCueTags(s as String) as String
    out = ""
    ' Mid() is 0-based on this firmware. Starting at 1 skipped character 0 of every
    ' cue and ran one past the end, so "Not only show it" was drawn as "ot only show
    ' it". This was previously read as the overlay Label clipping its first glyphs and
    ' worked around with a wider box and padding; the text itself was already short a
    ' letter before it ever reached the Label.
    i = 0
    skip = false
    skipBrace = false
    n = s.Len()
    while i < n
        ch = s.Mid(i, 1)
        if ch = "<"
            skip = true
        else if ch = ">"
            skip = false
        else if ch = "{"
            skipBrace = true
        else if ch = "}"
            skipBrace = false
        else if skip = false and skipBrace = false
            out = out + ch
        end if
        i = i + 1
    end while
    return decodeCueEntities(out.Trim())
end function

function decodeCueEntities(s as String) as String
    if s = "" then return s
    s = s.Replace("&amp;", "&")
    s = s.Replace("&lt;", "<")
    s = s.Replace("&gt;", ">")
    s = s.Replace("&quot;", Chr(34))
    s = s.Replace("&apos;", "'")
    s = s.Replace("&nbsp;", " ")
    return s
end function

' Pad each line so a centered custom-font Label cannot clip the first or last glyph.
function padCueText(s as String) as String
    if s = invalid or s = "" then return s
    lines = s.Split(Chr(10))
    out = ""
    i = 0
    while i < lines.Count()
        bit = "  " + lines[i] + "  "
        if out = "" then out = bit else out = out + Chr(10) + bit
        i = i + 1
    end while
    return out
end function

function parseVtt(body as String) as Object
    cues = []
    if body = invalid or body = "" then return cues
    ' Drop a UTF-8 / UTF-16 BOM so the WEBVTT header still matches.
    if body.Len() > 0 and Asc(body.Left(1)) = 65279 then body = body.Mid(2)
    lines = body.Replace(Chr(13) + Chr(10), Chr(10)).Replace(Chr(13), Chr(10)).Split(Chr(10))
    i = 0
    n = lines.Count()
    while i < n
        line = lines[i].Trim()
        i = i + 1
        skipLine = false
        if line = "" then skipLine = true
        if skipLine = false and (line = "WEBVTT" or line.Left(6) = "WEBVTT") then skipLine = true
        if skipLine = false and (line.Left(4) = "NOTE" or line.Left(5) = "STYLE" or line.Left(6) = "REGION") then skipLine = true
        arrow = 0
        if skipLine = false then arrow = line.Instr("-->")
        if skipLine = false and arrow >= 0
            ' Instr is 0-based: Left(arrow) is the start time (parseVttTime trims
            ' the separating space) and Mid(arrow+3) is the rest.
            t0 = parseVttTime(line.Left(arrow))
            t1 = parseVttTime(line.Mid(arrow + 3))
            text = ""
            while i < n
                row = lines[i]
                i = i + 1
                if row.Trim() = "" then exit while
                bit = stripCueTags(row)
                if bit <> ""
                    if text = "" then text = bit else text = text + Chr(10) + bit
                end if
            end while
            if text <> "" and t1 > t0
                c = {}
                c.t0 = t0
                c.t1 = t1
                c.text = text
                cues.Push(c)
            end if
        end if
    end while
    return cues
end function

sub hideCueOverlay()
    if m.cueBox <> invalid then m.cueBox.visible = false
    if m.cueLabel <> invalid then m.cueLabel.text = ""
    if m.cueShadow <> invalid then m.cueShadow.text = ""
    m.cueIdx = -1
end sub

' The Video node notifies `position` only about once a second, so cues driven off
' m.position alone land up to a second late - very visible on dialogue. Read the node
' directly on a 0.25s tick instead, and keep m.position as the fallback.
function cueClock() as Float
    p = m.position
    if m.video <> invalid
        vp = AsFloat(m.video.position)
        if vp > 0
            if m.streamBase > 0 and vp < m.streamBase - 2
                p = vp + m.streamBase
            else
                p = vp
            end if
        end if
    end if
    return p
end function

sub onCueTick()
    updateCueOverlay()
end sub

sub updateCueOverlay()
    if m.cues = invalid or m.cues.Count() = 0
        if m.cueTimer <> invalid
            m.cueTimer.control = "stop"
            m.cueTicking = false
        end if
        hideCueOverlay()
        return
    end if
    if m.cueTimer <> invalid and m.cueTicking <> true
        m.cueTimer.control = "start"
        m.cueTicking = true
    end if
    ' Title time (stream-relative clock + streamBase). A positive delay shows cues
    ' later, matching Android 2.9.2.
    clock = cueClock() - (m.subDelayMs / 1000.0)
    text = ""
    found = -1
    i = 0
    while i < m.cues.Count()
        c = m.cues[i]
        if clock >= c.t0 and clock < c.t1
            text = c.text
            found = i
            exit while
        end if
        i = i + 1
    end while
    if found = m.cueIdx and text <> "" then return
    m.cueIdx = found
    if text = ""
        hideCueOverlay()
        return
    end if
    shown = padCueText(text)
    if m.cueLabel <> invalid then m.cueLabel.text = shown
    if m.cueShadow <> invalid then m.cueShadow.text = shown
    ' Sit above the transport when the HUD is open.
    y = 880
    if m.hud <> invalid and m.hud.visible = true then y = 760
    if m.cueBox <> invalid
        m.cueBox.translation = [0, y - 880]
        m.cueBox.visible = true
    end if
end sub





' Sidecar WebVTT only renders when the caption mode is on. This was never set, so a
' selected text track could be loaded and still show nothing.
sub setCaptionMode(on as Boolean)
    ' Keep the Video node's own caption renderer off. Sidecars are drawn by the
    ' overlay; leaving this On helped trigger the HLS HTTP err in 1.0.2.
    if m.video <> invalid then m.video.globalCaptionMode = "Off"
    if on <> true then hideCueOverlay()
end sub

sub cycleSubtitles()
    ' Cycle: off -> first text track -> ... -> first image track (burn, restart) -> off
    if m.pb = invalid or type(m.pb.subtitles) <> "roArray" or m.pb.subtitles.Count() = 0
        Toast(m.top, "No captions on this title")
        flashHud()
        return
    end if
    subs = m.pb.subtitles
    ' find current index
    cur = -1
    i = 0
    while i < subs.Count()
        if AsStr(subs[i].key) = m.subKey then cur = i
        i = i + 1
    end while
    nxt = cur + 1
    if nxt >= subs.Count()
        applySubtitle(-1)
    else
        applySubtitle(nxt)
    end if
end sub

sub onCaptionsKey()
    if m.video <> invalid and m.video.captionsKey = true
        m.video.captionsKey = false
        cycleSubtitles()
    end if
end sub

sub onScreenKey()
    k = AsStr(m.video.screenKey)
    if k <> "" then handleKey(k)
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    return handleKey(key)
end function

' Shared by real key events (the pickers' LabelList bubbles them up) and by keys
' relayed from PlayerVideo while the video itself holds focus.
function handleKey(key as String) as Boolean
    ' The captions picker is modal. The LabelList handles up/down/OK itself; swallow
    ' everything else so Left/Right do not seek the video behind the menu.
    if m.capMenu <> invalid and m.capMenu.visible = true
        if key = "back"
            closeCaptions()
            return true
        end if
        return false
    end if
    if m.qMenu <> invalid and m.qMenu.visible = true
        if key = "back"
            closeQuality()
            return true
        end if
        return false
    end if

    if key = "back"
        closePlayer()
        return true
    else if key = "OK" or key = "play"
        if m.hudZone = "chips" and m.hud.visible
            if m.chipIdx = 0 then openCaptions() else openQuality()
            return true
        end if
        togglePause()
        return true
    else if (key = "right" or key = "left") and m.hudZone = "chips" and m.hud.visible
        if key = "right" and m.chipIdx < 1 then m.chipIdx = m.chipIdx + 1
        if key = "left" and m.chipIdx > 0 then m.chipIdx = m.chipIdx - 1
        flashHud()
        return true
    else if key = "right" or key = "fastforward"
        seekBy(10)
        return true
    else if key = "left" or key = "rewind"
        seekBy(-10)
        return true
    else if key = "down"
        ' Down shows the HUD on the transport row; Up jumps to the chips. "*" cannot
        ' be used on Roku TV hardware - the OS grabs it for its own Settings panel.
        m.hudZone = "transport"
        flashHud()
        return true
    else if key = "up"
        m.hudZone = "chips"
        if m.chipIdx < 0 or m.chipIdx > 1 then m.chipIdx = 0
        flashHud()
        return true
    else if key = "options" or key = "info"
        ' Still honoured on devices that do deliver it (streaming players rather
        ' than Roku TVs), via the PlayerVideo subclass.
        openCaptions()
        return true
    end if
    return false
end function
