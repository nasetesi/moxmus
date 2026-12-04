sub init()
    m.top.functionName = "runTask"
end sub

sub runTask()
    req = m.top.request
    out = { ok: false, status: 0, body: "", json: invalid, error: "", token: "", id: "", url: "", retryAfter: 0 }
    if req = invalid
        out.error = "No request"
        m.top.response = out
        return
    end if
    if req.id <> invalid then out.id = req.id
    url = req.url
    if url <> invalid then out.url = url
    method = "GET"
    if req.method <> invalid and req.method <> "" then method = UCase(req.method)
    token = ""
    if req.token <> invalid then token = req.token

    xfer = CreateObject("roUrlTransfer")
    port = CreateObject("roMessagePort")
    xfer.SetPort(port)
    xfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
    xfer.InitClientCertificates()
    xfer.EnableEncodings(true)
    xfer.RetainBodyOnError(true)
    ' 0.1.4: keep a cookie jar so Set-Cookie can be read via GetCookies.
    ' Many Roku builds omit Set-Cookie from GetResponseHeadersArray.
    if FindMemberFunction(xfer, "EnableCookies") <> invalid then xfer.EnableCookies()
    xfer.SetUrl(url)
    ua = UserAgent()
    xfer.AddHeader("User-Agent", ua)
    xfer.AddHeader("Accept", "application/json")
    if token <> ""
        xfer.AddHeader("Cookie", "ms_session=" + token)
        xfer.AddHeader("Authorization", "Bearer " + token)
        xfer.AddHeader("X-Movinite-Session", token)
    end if
    if req.headers <> invalid
        for each k in req.headers
            xfer.AddHeader(k, req.headers[k])
        end for
    end if

    started = false
    if method = "POST" or method = "PUT"
        xfer.AddHeader("Content-Type", "application/json; charset=utf-8")
        body = "{}"
        if req.body <> invalid
            if GetInterface(req.body, "ifString") <> invalid
                body = req.body
            else
                body = FormatJson(req.body)
            end if
        end if
        if method = "PUT" then xfer.SetRequest("PUT")
        started = xfer.AsyncPostFromString(body)
    else if method = "DELETE"
        xfer.SetRequest("DELETE")
        started = xfer.AsyncGetToString()
    else
        started = xfer.AsyncGetToString()
    end if
    if not started
        out.error = "Could not start the request"
        m.top.response = out
        return
    end if

    timeout = 20000
    if req.timeout <> invalid then timeout = req.timeout
    msg = wait(timeout, port)
    if msg = invalid
        out.error = "The server did not answer in time"
        m.top.response = out
        return
    end if
    if type(msg) <> "roUrlEvent"
        out.error = "Unexpected response"
        m.top.response = out
        return
    end if
    out.status = msg.GetResponseCode()
    out.body = msg.GetString()
    headers = msg.GetResponseHeadersArray()
    if headers = invalid then headers = msg.GetResponseHeaders()
    ' 1.0.23: the server names its own retry time (503 for a share that is not
    ' answering, server 2.9.4). 0 means it did not say.
    ra = HeaderValue(headers, "Retry-After")
    if ra = "" then ra = HeaderValue(msg.GetResponseHeaders(), "Retry-After")
    if ra <> "" then out.retryAfter = AsInt(ra)
    if out.body <> "" and (Left(out.body.Trim(), 1) = "{" or Left(out.body.Trim(), 1) = "[")
        out.json = ParseJson(out.body)
    end if
    ' Prefer a token in the JSON (2.6.4+), then the cookie jar, then headers.
    tok = SessionTokenFrom(out.json, headers, xfer, url)
    if tok = "" and headers <> invalid
        alt = msg.GetResponseHeaders()
        if alt <> invalid then tok = ParseSetCookie(alt, "ms_session")
    end if
    if tok <> "" then out.token = tok
    if out.status >= 200 and out.status < 300
        out.ok = true
    else if out.status = 401
        out.error = "Not signed in"
    else if out.status = 429
        out.error = "Too many tries; wait a moment"
    else if out.status = 403
        out.error = "This account cannot do that"
    else if out.status <= 0
        out.error = "Could not reach the server"
    else
        ' FastAPI often returns {"detail": "..."}
        err = ""
        if type(out.json) = "roAssociativeArray"
            if GetInterface(out.json.detail, "ifString") <> invalid
                err = out.json.detail
            end if
        end if
        if err = "" and out.body <> "" then err = out.body.Left(180)
        if err = "" then err = "Request failed (" + AsStr(out.status) + ")"
        out.error = err
    end if
    m.top.response = out
end sub
