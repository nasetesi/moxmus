sub init()
    m.top.functionName = "runLoop"
end sub

' One long poll after another for as long as the channel is signed in. The server
' answers after at most 25s (WAIT_MAX_S) whether or not there is anything to do, so
' the local timeout has to be comfortably above that - 37s, matching the Android app.
sub runLoop()
    backoff = 2
    while m.top.enabled = true
        base = AsStr(m.top.serverUrl)
        tok = AsStr(m.top.session)
        if base = "" or tok = ""
            sleep(2000)
            backoff = 2
        else
            res = pollOnce(base, tok)
            if res = "ok"
                backoff = 2
            else if res = "old"
                ' 404/405: the server predates 2.9.10. Ask again in 10 minutes rather
                ' than hammering an endpoint that does not exist.
                FocusLog("play-on: server has no play-on endpoint; retrying in 10 min")
                waitCancellable(600000)
                backoff = 2
            else if res = "auth"
                ' 401/403: stop until the next sign-in refreshes `session`.
                FocusLog("play-on: not signed in; listener stopping")
                return
            else
                waitCancellable(backoff * 1000)
                backoff = backoff * 2
                if backoff > 60 then backoff = 60
            end if
        end if
    end while
end sub

' Sleep in short slices so disabling the listener does not have to wait out a backoff.
sub waitCancellable(ms as Integer)
    left = ms
    while left > 0 and m.top.enabled = true
        slice = 500
        if left < slice then slice = left
        sleep(slice)
        left = left - slice
    end while
end sub

function pollOnce(base as String, tok as String) as String
    body = {
        device: AsStr(m.top.device),
        name: AsStr(m.top.deviceName),
        kind: "roku",
        app_version: AsStr(m.top.appVersion),
        wait_s: 25
    }
    p = m.top.playing
    if type(p) = "roAssociativeArray" and p.item_id <> invalid
        body.playing = { item_id: AsInt(p.item_id), position_s: AsFloat(p.position_s), paused: (p.paused = true) }
        if IsNonEmpty(AsStr(p.title)) then body.playing.title = AsStr(p.title)
    else
        body.playing = invalid
    end if

    xfer = CreateObject("roUrlTransfer")
    port = CreateObject("roMessagePort")
    xfer.SetPort(port)
    xfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
    xfer.InitClientCertificates()
    xfer.RetainBodyOnError(true)
    xfer.SetUrl(JoinUrl(base, "/api/play-on/listen"))
    xfer.AddHeader("User-Agent", UserAgent())
    xfer.AddHeader("Content-Type", "application/json; charset=utf-8")
    xfer.AddHeader("Accept", "application/json")
    xfer.AddHeader("Cookie", "ms_session=" + tok)
    xfer.AddHeader("Authorization", "Bearer " + tok)
    xfer.AddHeader("X-Movinite-Session", tok)
    if not xfer.AsyncPostFromString(FormatJson(body)) then return "err"

    msg = wait(37000, port)
    if msg = invalid
        xfer.AsyncCancel()
        return "err"
    end if
    if type(msg) <> "roUrlEvent" then return "err"
    code = msg.GetResponseCode()
    if code = 404 or code = 405 then return "old"
    if code = 401 or code = 403 then return "auth"
    if code < 200 or code >= 300 then return "err"
    j = ParseJson(msg.GetString())
    if type(j) <> "roAssociativeArray" then return "ok"
    c = j.command
    if type(c) = "roAssociativeArray" and IsNonEmpty(AsStr(c.id))
        FocusLog("play-on: command " + AsStr(c.action) + " item " + AsStr(c.item_id))
        m.top.command = c
    end if
    return "ok"
end function
