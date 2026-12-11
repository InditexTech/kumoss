# Deployment view

Source: https://inditextech.github.io/kumoss/prerelease/main/architecture/deployment-view/

This page describes how Kumoss’s containers are deployed on one Docker Compose stack, the operational notes that follow from that topology, and the architectural characteristics that result from the decisions described across this section.

## Infrastructure diagram

The block diagram below shows the deployment topology: every container in the Compose project, the host ports published by the proxy, and the calls between them. The user’s browser sits outside the bridge network on purpose.

![Kumoss Compose deployment topology: the stack’s containers on one bridge network, with only the proxy publishing host ports and the user’s browser outside the network](https://inditextech.github.io/kumoss/prerelease/main/_images/deployment-topology.png)

Pan, zoom, search, trace a relationship, switch themes. [Open in a new tab](https://inditextech.github.io/kumoss/prerelease/main/_attachments/deployment-topology.html)

/* Progressive enhancement for the block above. Guarded so that a page holding
   several diagrams runs this once, and deferred to DOMContentLoaded because a
   parse-time script cannot yet see the diagrams below it. */
(function () {
  if (window.__archifyEmbed) return
  window.__archifyEmbed = true

  /* The viewer's own interactive chrome. Its toolbar and zoom bar are
     position:fixed, so they always reach the bottom of whatever viewport the
     iframe gives them -- measuring them would make the height measurement
     below a fixpoint that can never shrink. Same selector list as
     docs/diagrams/capture-png.mjs, which hides them instead; here they stay
     visible and are only excluded from the measurement. */
  var CHROME = '.toolbar, .diagram-nav, .focus-chip, .guided-views, .archify-toast, .no-print'

  var style = document.createElement('style')
  style.textContent = [
    '.archify-actions{display:flex;flex-wrap:wrap;gap:.35rem .9rem;align-items:baseline;',
    'margin-block:-.65rem 1.5rem;font-size:.875rem;line-height:1.5}',
    '.archify-hint{opacity:.72}',
    '.archify-frame{width:100%;border:0;display:block}',
    /* A viewer is ~800KB and takes real time to arrive, so it loads out of
       the way while the still stays on screen, and is only swapped in once
       it has something to show. Off-screen rather than display:none: a
       display:none iframe has no viewport, so the application inside would
       not lay out, and revealing it would show an empty frame anyway --
       which is the whole failure this avoids. */
    '.archify-frame[data-archify-loading]{position:absolute;left:-99999px;top:0}',
    /* Only while the viewer is live. The still image is centred by the theme
       inside the narrower .imageblock; the frame is centred by this margin
       inside the wider one. */
    '.imageblock.archify-live{margin-inline:auto}',
    /* The theme insets an image block's contents by 40px, which puts the
       diagram 40px right of every heading and paragraph on the page. Those
       do line up with each other: a heading's box starts 64px further left
       than its text, because the theme carves that gutter with a negative
       margin and an equal padding to hold the hover anchor. So the column
       edge is where the text sits, and the diagram was the one thing off it.
       Dropped on both forms, so activating a block does not shift it. */
    '.imageblock.archify-block > .content{padding-inline:0}',
  ].join('')
  document.head.appendChild(style)

  /* The .imageblock wrapper is what escapes the 820px .sectionbody cap
     (`width: min(calc(var(--content-max-width)*1.25), var(--doc-inset-cap))`),
     so the viewer is swapped in inside it rather than in place of it. */
  function blockFor (actions) {
    var el = actions.previousElementSibling
    while (el && !el.classList.contains('imageblock')) el = el.previousElementSibling
    return el
  }

  /* Width is the only lever on how large the viewer draws: its SVG comes out
     at roughly 0.9x the viewport width it is given, and viewport height barely
     moves it. But --doc-inset-cap holds .imageblock at 1025px however wide the
     window gets, which on a large display leaves the whole right half of the
     article column unused. Track the column instead, so a 2560px screen gets
     a 1490px frame rather than the still's 945px. */
  function columnWidth (block) {
    var column = block.closest('.doc')
    return column ? column.clientWidth : 0
  }

  function widen (block) {
    var width = columnWidth(block)
    if (width) block.style.width = width + 'px'
  }

  /* Height of the real content, which is not the same as the document height:
     the viewer is a full-viewport application, so both scrollHeight and body
     height just echo back the height we set. Measure the lowest visible
     content edge instead, ignoring the fixed chrome. */
  function contentHeight (frame) {
    var doc = frame.contentDocument
    if (!doc) return 0
    var view = doc.defaultView
    var root = doc.querySelector('.container') || doc.body
    var nodes = root.querySelectorAll('*')
    var bottom = 0
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i]
      var computed = view.getComputedStyle(node)
      if (computed.display === 'none' || computed.visibility === 'hidden' || computed.opacity === '0') continue
      if (computed.position === 'fixed' || node.closest(CHROME)) continue
      var rect = node.getBoundingClientRect()
      if (!rect.width || !rect.height) continue
      bottom = Math.max(bottom, rect.bottom)
    }
    return bottom ? Math.ceil(bottom + 24) : 0
  }

  /* A wider frame makes the viewer draw a larger diagram, which makes it
     taller, which is the measurement that sized the frame. Settle it over a
     few bounded passes instead of assuming one is enough, and stop once the
     change is not worth another reflow.

     A measurement of zero means the viewer has not laid itself out yet, not
     that it never will: each one is a whole application, and end-to-end-flow
     loads five of them at once over a cold cache. Keep waiting, because
     giving up here strands the frame at its seeded height for good. */
  function fit (frame, pass, waits) {
    var height = contentHeight(frame)
    if (!height) {
      if ((waits || 0) < 60) setTimeout(function () { fit(frame, pass, (waits || 0) + 1) }, 250)
      return
    }
    var current = parseInt(frame.style.height, 10) || 0
    if (Math.abs(height - current) < 8) return
    frame.style.height = height + 'px'
    if ((pass || 0) < 3) setTimeout(function () { fit(frame, (pass || 0) + 1, 0) }, 250)
  }

  /* Replaces one still with its viewer, then calls `done` to free the slot for
     the next one -- on load, or on the breaker below, whichever comes first.

     The still stays on screen for the whole download. An earlier version put
     the frame in place the moment it was created, which left a blank grey
     panel where the diagram had been until ~800KB arrived: on a fast static
     server that is a flicker, on anything slower it is the whole reading
     experience. So the frame loads off-screen, at the size it is about to
     occupy, and the swap happens in one synchronous block. */
  function activate (actions, done) {
    var block = blockFor(actions)
    if (!block || block.classList.contains('archify-live')) return done()
    var content = block.firstElementChild || block
    var still = content.querySelector('img')

    var frame = document.createElement('iframe')
    frame.className = 'archify-frame'
    frame.title = actions.dataset.archifyTitle || 'Interactive diagram'
    /* Load it at the size it will be revealed at, so the viewer lays out for
       the real column and appearing costs no second reflow. Antora writes no
       width/height on the still, so one that has not decoded yet measures
       zero: fall back to a nominal height rather than a collapsed frame. */
    var seed = still ? Math.round(still.getBoundingClientRect().height) : 0
    frame.style.height = (seed > 120 ? seed : 620) + 'px'
    frame.style.width = (columnWidth(block) || block.clientWidth || 900) + 'px'
    frame.setAttribute('data-archify-loading', '')

    /* Everything that makes the frame visible, in one go, so no intermediate
       state is ever painted. The frame is never moved in the DOM --
       re-inserting an iframe reloads it, which would throw away the wait --
       so the still is removed around it instead. */
    function reveal () {
      frame.removeAttribute('data-archify-loading')
      frame.style.width = ''
      /* .imageblock is display:flex and .content is a shrink-wrapping flex
         item: the image sized it by its own intrinsic width, but an iframe
         has none, so .content would collapse to the UA's 300px iframe default
         and the frame's width:100% would resolve against an indefinite
         container. Pin .content to the flex container's width so the
         percentage has something definite to resolve against. */
      content.style.width = '100%'
      block.classList.add('archify-live')
      widen(block)
      for (var i = content.children.length - 1; i >= 0; i--) {
        if (content.children[i] !== frame) content.children[i].remove()
      }
    }

    /* One viewer loads at a time, so a frame that never fires load would hold
       the queue for good and strand every diagram below it as a still.
       Release the slot after a generous wait; this frame still reveals itself
       if it turns up late. */
    var settled = false
    function settle () {
      if (settled) return
      settled = true
      done()
    }
    setTimeout(settle, 15000)

    frame.addEventListener('load', function () {
      /* The viewer repeats its own title as an <h1> above the diagram, and
         every page that embeds one already carries that line as the section
         heading right above the frame. Two of the same sentence is one too
         many, and at column width the repeat wraps onto a second line and
         runs into the viewer's own toolbar. Hidden here rather than removed
         from the specification: a title is required there, and the "Open in a
         new tab" page has no surrounding heading to make it redundant. Same
         document, same origin, so this is a stylesheet and not a message. */
      var inner = frame.contentDocument
      if (inner) {
        var hide = inner.createElement('style')
        hide.textContent = '.container > .header{display:none}'
        inner.head.appendChild(hide)
      }

      /* `load` means the viewer's assets arrived and its scripts ran, not that
         it has drawn: the SVG appears in a later layout pass. Revealing on
         load alone shows the viewer's own empty panel for a frame or two, so
         wait for the drawing to exist -- briefly, and then reveal anyway,
         because a viewer that never draws must not keep the still forever. */
      var tries = 0
      ;(function ready () {
        var drawn = false
        try { drawn = !!(inner && inner.querySelector('svg')) } catch (e) { drawn = true }
        if (!drawn && ++tries <= 20) return void setTimeout(ready, 100)

        reveal()
        settle()

        /* Only now is the frame in the flow at its final width, so this is
           where the height measurement belongs. */
        setTimeout(function () { fit(frame, 0) }, 400)
        var width = 0
        new ResizeObserver(function () {
          /* Width only: observing our own height would loop against fit(). */
          var next = Math.round(frame.getBoundingClientRect().width)
          if (next === width) return
          width = next
          fit(frame, 0)
        }).observe(frame)
      })()
    })

    content.appendChild(frame)
    frame.src = actions.dataset.archifySrc
  }

  /* A page can hold five of these and each is a whole application of roughly
     800KB, so they are loaded strictly one at a time.

     Serial, not merely staggered. An earlier version started one every 900ms,
     which on a slow origin simply put all five in flight together: a browser
     opens about six connections per origin, five long downloads take nearly
     all of them, and the next click on the navigation sidebar gets no socket
     at all. That is not a slow page, it is a page that has stopped answering
     -- the network panel shows the navigation cancelled with zero bytes
     transferred. One viewer at a time bounds the cost to a single connection
     however slow the origin is, and the reader keeps a still until its
     replacement is ready, so nothing is lost by waiting.

     Proximity decides the order and never whether. Two earlier versions let it
     decide whether, and both stranded the lower diagrams as stills for good:
     the reader saw a tiny illegible image where a viewer should be. The cause
     outlives either mechanism. Antora writes no width or height on a still, so
     every image reflows everything below it as it decodes -- which means a
     block can be carried into range with no event to announce it. An
     IntersectionObserver's one-shot entry arrives against a position the block
     no longer holds; a rect read on scroll is never stale, but nothing reads it
     once the reader stops scrolling. Working through the whole queue removes
     that class of failure instead of widening the window it hides in: being
     near a diagram only brings it forward. */
  function enhance () {
    var pending = []
    var actions = document.querySelectorAll('.archify-actions[data-archify-src]')
    for (var i = 0; i < actions.length; i++) {
      var block = blockFor(actions[i])
      if (!block) continue
      /* Marks the blocks this script owns, so the stylesheet above can reach
         them while they are still stills. */
      block.classList.add('archify-block')
      pending.push(actions[i])
    }
    if (!pending.length) return

    var queued = false
    var running = false

    function stop () {
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
    }

    /* Leaving the page ends the queue. Without this, a click on the navigation
       sidebar races a pump that is about to start another ~800KB viewer: the
       browser asks for the next document while this page opens one more
       connection for a viewer nobody will ever see, and on a slow origin the
       navigation is what waits. The reader reads that as a page that has
       stopped answering. Nothing below needs the queue once the document is
       on its way out. */
    window.addEventListener('pagehide', function () {
      pending.length = 0
      stop()
    })

    /* One observer for the whole column, not one per diagram. Every live block
       tracks the same element, so five separate observers on it did the same
       work five times over on every resize. */
    var column = document.querySelector('.doc')
    if (column) {
      new ResizeObserver(function () {
        var live = document.querySelectorAll('.imageblock.archify-live')
        for (var i = 0; i < live.length; i++) widen(live[i])
      }).observe(column)
    }

    /* The one place a viewer is ever started. Nothing else calls activate, so
       there is exactly one download in flight no matter what triggers a
       pump -- scroll, resize, or the previous one finishing. */
    function pump () {
      if (running || !pending.length) return
      running = true
      activate(pending.shift(), function () {
        running = false
        if (pending.length) setTimeout(pump, 250)
        else stop()
      })
    }

    /* Reorders what is left so anything the reader can nearly see goes next,
       and never activates anything itself. A diagram already passed keeps its
       place in the queue: the saving worth having is not loading five viewers
       at once, not reclaiming one that has scrolled off the top. */
    function promote () {
      queued = false
      var visible = []
      var rest = []
      for (var i = 0; i < pending.length; i++) {
        var block = blockFor(pending[i])
        var close = block && block.getBoundingClientRect().top <= window.innerHeight + 400
        ;(close ? visible : rest).push(pending[i])
      }
      pending = visible.concat(rest)
      pump()
    }

    function schedule () {
      if (queued) return
      queued = true
      requestAnimationFrame(promote)
    }

    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    promote()
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', enhance)
  else enhance()
})()

Named volumes are written into each container’s subtitle instead of being drawn as separate nodes (`core_db_data`, `object_storage_data`, `workspaces`, and the `langfuse_*` volumes), and Langfuse’s six containers — `langfuse-web`, `langfuse-worker`, `langfuse-db`, `langfuse-clickhouse`, `langfuse-redis`, and the one-shot `langfuse-bucket` — are folded into one langfuse node. Two edges are left out because the [system architecture diagram](../architecture.md) already carries them — the core’s OTLP traces and prompt calls to Langfuse, and the proxy’s port 9000 path to object storage — and the connections that leave the stack (LLM and git provider APIs from the core, the Slack webhook from notifications) appear in the notes beside the diagram rather than as external nodes.

Only the proxy publishes host ports; all other containers are reachable solely on the internal network. The `workspaces` volume is the one mount shared by two containers (core and iac), which is what lets the iac service run the IaC engine against the core’s git clones. Both containers run as the same unprivileged user (`kumoss`, uid/gid 10001, fixed by the `KUMOSS_UID`/`KUMOSS_GID` build args) so files either one creates are writable by the other. Additional Compose hardening for the iac container (dropping all capabilities, `no-new-privileges`, a read-only root filesystem, and CPU/memory/pid limits) was prototyped but is not present in the checked-in `docker-compose.yml`; it remains a recommended deployment hardening because the container executes provider code from generated HCL.

## Operational notes

The Compose stack described here is the **local/non-production** deployment model and the reference topology for production. The Helm chart in `charts/kumoss` maps the same topology onto Kubernetes; see [Deploy with Helm](../guides/deploy-with-helm.md).

### Topology

- All the containers share one Docker bridge network. Only `proxy` publishes host ports: 80 (SPA, API, SSE), 9000 (presigned object-storage access) and 3000 (the Langfuse UI, on a port of its own because the stock Langfuse image cannot be served under a path); every other service is internal-only via `expose`.
- Compose `depends_on` orders start-up: core waits for core-db, notifications, mapping, iac, Redis, and object storage to start, and for `langfuse-web` to be **healthy** (a cold Langfuse migrates its databases first); the proxy waits for core, `langfuse-web`, and object storage. Langfuse’s web and worker wait for healthy langfuse-db, ClickHouse and Redis and for `langfuse-bucket` to have created their bucket, and the worker also for a healthy web. SearXNG has no dependency ordering — the core calls it per request, so a missing or slow engine surfaces only as the `web_search` tool’s "unavailable" result. The prompt seeder still retries, for platforms without that ordering.
- Named volumes persist state: `core_db_data`, `object_storage_data`, `workspaces`, and Langfuse’s `langfuse_db_data`, `langfuse_clickhouse_data`, `langfuse_clickhouse_logs` and `langfuse_redis_data`.

### Core start-up

The FastAPI lifespan enforces a strict order: database, then Redis, then object-storage bucket creation, then Langfuse prompt seeding. Failure of any step aborts boot. Git credential configuration follows and is best-effort.

Configuration comes from a single `config.yaml`, read once at startup from `/etc/kumoss/config.yaml` (or the path in `KUMOSS_CONFIG`). The core Dockerfile bakes the repository’s copy into the image, and the checked-in Compose file bind-mounts it over that path, so a change needs a core restart; without a mount, it needs an image rebuild.

Secrets never appear in the file: *env fields name environment
variables (database URL, service bearer tokens, storage keys, git
personal access token), and the core validates at boot that every
enabled service’s token and every referenced LLM credential resolves.
Each `KUMOSS<SERVICE>_TOKEN` must match between the core’s outbound
client and the sidecar’s inbound validation.

Authentication needs no secret: the `oidc` block and `admin.default_root_email` are plain configuration that Pydantic validates at load, so an `issuer_url` without a `client_id` fails the boot; discovery and JWKS are fetched lazily on the first request, so a wrong or unreachable issuer surfaces as a `401` at first login, not at boot. Operationally, what matters here is that enabling or changing OIDC means `docker compose restart core`, and that the IdP must have `<origin>/auth/callback` registered as the SPA redirect URI.

## Operational limits and single-instance assumptions

The stack is designed as one core process. These are the consequences to plan for before running more than one:

- **Runs are in-process background tasks.** A core crash or restart mid-run leaves `sessions.in_flight = true` with no lease and no expiry, and the compare-and-set will refuse the session for ever; recovery is a manual `UPDATE sessions SET in_flight = false`.
- **The `workspaces` volume must be shared and persistent across replicas.** A pinned plan lives on disk at `/workspaces/<session>/pinned`, so an apply routed to a replica that did not run the generate round finds no pinned plan and fails the session.
- **Only the PostgreSQL compare-and-set is replica-safe.** Redis holds no locks; its single-flight registry is an in-process `asyncio.Lock` per key, so it de-duplicates cache misses within one process only.
- **Static storage credentials are rendered in plaintext** into `backend_override.tf` on the shared volume when Kumoss-managed state is used with access/secret keys or an Azure account key. Prefer credential chains or workload identity where the provider allows it.
- **One Git identity for every user.** All pushes and pull requests use the single PAT in `GIT_TOKEN`, and commits are authored, by default, as `Kumoss <kumoss@noreply.invalid>` (`git.author_name` / `git.author_email`), so repository history attributes nothing to the requesting user — the session record in core-db is the audit trail.
- **The artifact proxy on port 9000 answers** `Access-Control-Allow-Origin: *`. Presigned URLs are the only access control on that port.

## Architectural characteristics

- **Ports and adapters.** Domain services depend on interfaces, infrastructure adapters implement them, and a per-run factory wires the object graph explicitly, so LLM providers, git hosts, Terraform execution, and storage backends are replaceable through configuration alone.
- **Contract-first sidecars.** OpenAPI specifications are the authoritative boundary, with generated clients on one side and, on the other, intentionally minimal bundled implementations for IaC, notifications and mapping, inviting substitution in enterprise deployments; the authorization contract ships without an implementation, as an optional extension point you implement yourself.
- **Deliberately direct execution.** Pipelines run as in-process background tasks with a database compare-and-set as the only concurrency control; sidecar calls are synchronous HTTP with job polling rather than event-driven messaging; SSE progress derives from status polling. These are visible trade-offs, not accidents.
- **Deep, centralized telemetry.** Model calls, tool executions, and engine runs are traced to Langfuse, which doubles as the runtime prompt registry, making prompt management an operational concern rather than a code change. No tracing decorator exports anything when the wrapped call raises: most of them build the span only **after** the call returns, and the chain decorator, which does create its span first, never ends it on an exception. Failures are therefore visible in the logs and the session status, not as error spans, and the sidecars are not instrumented at all.
- **LLM checks LLM, code decides.** The intent check is a separate agent loop with no repository access at all — its only tool is the sentinel `report_intent_findings`, and it judges only whether the plan does what the session’s requests ask; the pass/fail verdict is computed deterministically from the structured violations it reports, and the resulting database lock is what actually stops a non-compliant plan from being applied. The compliance policy, evaluated by OPA before the intent check, adds findings that do not depend on a model at all.
- **Stateless, local identity.** The core trusts only a signed JWT from the single configured issuer, validates it on every request without an introspection round-trip, and keeps users, roles, and session ownership in its own database, so federation, MFA, and session policy stay the identity provider’s concern.
