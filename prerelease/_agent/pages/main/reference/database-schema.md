# Database schema

Source: https://inditextech.github.io/kumoss/prerelease/main/reference/database-schema/

core-db is Kumoss’s system of record: who the users are, what they asked for, and what each run produced. Thirteen tables hold it. Everything else — traces, cached session facts, the generated files themselves — lives outside this database.

![The twelve tables of core-db: users above sessions, the five tables owned by a session, the four artifact-metadata tables owned by a round, and the shared artifacts table](https://inditextech.github.io/kumoss/prerelease/main/_images/database-schema.png)

Pan, zoom, search, trace a relationship, switch themes. [Open in a new tab](https://inditextech.github.io/kumoss/prerelease/main/_attachments/database-schema.html)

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

## Conventions

Every table follows the same three rules, so they are stated once here rather than repeated per table:

- Each table has an auto-incrementing integer `id` primary key, plus `created_at` and `updated_at` timestamps that carry a time zone.
- A child’s foreign key is named after its parent — `session_id`, `round_id`, `user_id`, `artifact_id` — and is indexed.
- Two uniqueness rules exist: `users` is unique on `(issuer, subject)`, and `rounds` is unique on `(session_id, number)`.

## The tables

| Table | Belongs to | What it records |
| --- | --- | --- |
| `users` | — | One row per identity, keyed by the OIDC `(issuer, subject)` pair, with `email`, `display_name`, and the two role columns. |
| `sessions` | `users` | One request from creation to completion: a public `uuid`, the `operation`, and the `in_flight` and `is_blocked` flags. |
| `rounds` | `sessions` | One turn within a session — its `number` and the `query` that drove it. Numbers restart at each session. |
| `workspaces` | `sessions` | The repository the session works against: `uri`, `branch`, and the `root_path` within it, plus the nullable `project_identifier` the session’s first call named the repository by, sent to the IaC sidecar on every command (migration `0003`; null for sessions without one and for those created before it). |
| `terraform_providers` | `sessions` | One row per Terraform provider the session’s root module uses: `provider` is the provider type name (`azurerm`, `google`, `aws`, `oci`, `kubernetes`, `vsphere`, `random`…​), and `scope_id` is its subscription, project, account or compartment for `azurerm`, `google`, `aws` and `oci`, null for the others. Written when the session’s first call has set up the root module’s [manifest](root-module-manifest.md). |
| `histories` | `sessions` | The conversation carried across rounds: the `first_query` and a JSON `payload` of what followed. |
| `statuses` | `sessions` and `rounds` | The progress trail. Each row is one `status` value and an optional `message`; this is what the browser sees streaming. |
| `pull_requests` | `rounds` | A pull request the round opened: the git `provider`, its `number`, and its `url`. |
| `artifacts` | — | Metadata for one stored object: its `uri` in object storage, its `content_type`, and its `file_size_bytes`. Shared, not session-scoped. |
| `terraform_plans` | `rounds` and `artifacts` | A plan produced by a round, with the `targets` it was narrowed to. |
| `reports` | `rounds` and `artifacts` | A report produced by a round, tagged with its `type`. |
| `compliance_checks` | `rounds` and `artifacts` | The compliance check of a generate round: its `passed` verdict, with the full findings in the stored object. |
| `code_changes` | `rounds` and `artifacts` | One generated or modified file, by `file_name`. |

The four artifact-metadata tables — `terraform_plans`, `reports`, `compliance_checks`, and `code_changes` — each point at both a round and an artifact. The round says which turn produced it; the artifact says where the bytes are. The bytes themselves are never in the database.

## Enumerated columns

Six columns are constrained to a fixed set of values:

| Column | Table | Values |
| --- | --- | --- |
| `operation_role` | `users` | `developer`, `devops` |
| `panel_role` | `users` | `viewer`, `editor`, `admin` — nullable; no panel access when unset |
| `operation` | `sessions` | `generate`, `drift`, `import` |
| `status` | `statuses` | `started`, `filtering`, `generating`, `validating`, `report`, `apply`, `completed`, `uncompleted`, `failed` |
| `type` | `reports` | `generate`, `drift`, `import`, `apply` |
| `provider` | `pull_requests` | `github.com`, `dev.azure.com`, `gitlab.com` |

`terraform_providers.provider` is a plain `varchar(64)` column, not an enum: any Terraform provider type a root module declares is stored as is.

Note that `apply` is a report type and a progress status, but not a session operation: an apply runs inside the session that generated the plan rather than starting one of its own.

For what the two role columns actually permit, see [Roles and permissions](roles-and-permissions.md).

## Deleting a session

Deleting a session removes the five tables that hang off it — its workspaces, terraform providers, histories, statuses, and rounds — and, through the rounds, their pull requests, plans, reports, compliance checks, and code changes. Deleting a user removes that user’s sessions the same way. This is the dashed region in the diagram.

Two things stay behind. `artifacts` rows are shared and are never removed with a session; the objects they describe are managed in object storage on their own schedule. And the link from a round to its statuses does not cascade — statuses are cleaned up through the session that owns them, not through the round. That is the dashed edge in the diagram.

> **Important**
> These cascades are enforced by the application’s object mapper, not by database `ON DELETE CASCADE` clauses. A direct `DELETE` against PostgreSQL must first remove dependent rows (or it fails foreign-key checks), so use the ORM path.

## Changing the schema

The schema is versioned with [Alembic](https://alembic.sqlalchemy.org/). The revisions live in `core/src/infrastructure/database/migrations/versions/`, and the core applies any pending ones at startup, before it serves requests:

- **One transaction.** PostgreSQL DDL is transactional, so a failed migration leaves the schema untouched and the core does not start.
- **One core at a time.** A PostgreSQL advisory lock serializes cores that start together; the second finds nothing left to do.
- **Recorded.** The applied revision is kept in the `alembic_version` table.

### Adding a revision

1. Change the models in `core/src/infrastructure/database/models.py`.
2. From `core/`, with `KUMOSS_SQL_DATABASE_URL` pointing at a disposable database at the latest revision, generate the revision and read it through: autogenerate misses renames, data changes and enum values. ```bash alembic upgrade head alembic revision --autogenerate -m "describe the change" ```
3. Run `tests/infrastructure/database/test_migrations.py`. It fails when the migrations no longer build the same schema as the models, and it runs every downgrade.

A revision must apply to a database holding real data: add columns with a server default or as nullable, and move data in the same revision.

### Databases created before Alembic

Databases created before Alembic have tables but no `alembic_version`. The core adopts them on its first start, then applies the later revisions as usual:

1. It finishes the provider rename if still pending. The `terraform_providers.provider` column used to be a PostgreSQL enum of the core’s own names (`AZURE`, `GCP`, `AWS`, `OCI`, `KUBERNETES`, `VMWARE`). The step converts it to `varchar(64)`, renames the stored values to Terraform provider type names (`azure` → `azurerm`, `gcp` → `google`, `vmware` → `vsphere`, the rest lowercased), makes `scope_id` nullable, and drops the old `terraformprovider` enum type.
2. It records the baseline revision, `0001`.

A volume from before authentication cannot be adopted: sessions were keyed by a `username` column and there was no `users` table. The core refuses to start on it; migrate it by hand or recreate it. See [Upgrade notes](../guides/upgrade-notes.md).

For the other stores — Langfuse, Redis, object storage, and the workspaces volume — see [Data and state](../architecture/data-and-state.md).
