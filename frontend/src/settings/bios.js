/**
 * Settings → BIOS & system files.
 *
 * A list and one detail. The list has one row per console installed on this
 * box, all the same height: its name and one short verdict, the ones needing
 * a file first. The detail is the row under the cursor only: where to copy,
 * then each file with its state and the one sentence about it. Showing every
 * path and every note at once was the wall of text people got lost in.
 *
 * Consoles that are not installed are left out: a file for an emulator the
 * box does not have is not something this box needs. `GET /bios` still says
 * `installed` for every system; this page only keeps the true ones.
 *
 * Below the consoles, a row per file found in the bios folder, where the owner
 * drops everything: filed, not recognised, or waiting for a choice. That choice
 * (use the dropped file instead of the one in place) is the one action here.
 *
 * Nothing is downloaded here and nothing can be: these are files the owner
 * supplies, and the page says what is missing.
 */
import { PadHints } from '../lib/padKey.js'
import { asList, follow } from './list.js'

const needsFile = (b) => b.status !== 'ok'

/** Installed systems only, the ones needing a file first, then by name. */
export const biosRows = (rows) => asList(rows)
  .filter((b) => b.installed)
  .sort((a, b) => Number(needsFile(b)) - Number(needsFile(a)) || String(a.label).localeCompare(String(b.label)))

/** A system's verdict in two or three words. Optional files never change it. */
export const systemVerdict = (b) => {
  if (b.status === 'ok') return 'Ready'
  if (b.status === 'mismatch') return 'Wrong file'
  const missing = asList(b.files).filter((f) => f.required && f.status !== 'ok').length
  return missing > 1 ? `${missing} files missing` : 'File missing'
}

/** One file's state: `tone` is ok, bad, or quiet for an optional absent file. */
export const fileVerdict = (f) => {
  if (f.status === 'ok') return { tone: 'ok', text: f.verified ? 'Present, MD5 checked' : 'Present' }
  if (f.status === 'mismatch') return { tone: 'bad', text: 'Wrong file' }
  return f.required ? { tone: 'bad', text: 'Missing' } : { tone: 'quiet', text: 'Optional' }
}

/** "4/6 ready" for the category rail, counting installed systems only. */
export const biosSummary = (rows) => {
  const shown = biosRows(rows)
  return `${shown.filter((b) => b.status === 'ok').length}/${shown.length} ready`
}

const DROPPED = {
  kept: { tone: 'bad', text: 'Your choice' },
  failed: { tone: 'bad', text: 'Not filed' },
  unknown: { tone: 'bad', text: 'Not recognised' },
  waiting: { tone: 'quiet', text: 'Console not installed' },
  unneeded: { tone: 'quiet', text: 'Not needed' },
}

/** One dropped file's state in two or three words. */
export const droppedVerdict = (r) => DROPPED[r.outcome] || { tone: 'ok', text: 'In place' }

/** The files that need the player first, then the quiet ones, then what is in place. */
export const droppedRows = (rows) => {
  const rank = { bad: 0, quiet: 1, ok: 2 }
  return [...asList(rows)].sort((a, b) =>
    rank[droppedVerdict(a).tone] - rank[droppedVerdict(b).tone] || a.file.localeCompare(b.file))
}

/** What it is and what became of it, in a sentence or two. */
export const droppedDetail = (r) => {
  const what = r.label ? `${r.label}${r.system_label ? `, for ${r.system_label}` : ''}.` : ''
  const next = r.outcome === 'waiting' ? 'GameCore files it when you add this console.' : r.reason
  return [what, next].filter(Boolean).join(' ')
}

/** The hint under a kept file, by how far the player is: first press, second, sent. */
export const CHOICE = {
  '': '✕ Use this file instead',
  confirm: '✕ Press again to replace the one in place',
  sent: 'Replacing the one in place.',
}

export const createBiosPage = (sdk) => {
  const { html, useState, useEffect, useRef } = sdk.ui

  function Detail({ b }) {
    return html`<div class="gcs-bios-detail">
      <div class="gcs-bios-dhead">
        <span class="gcs-bios-dname">${b.label}</span>
        <span class="gcs-bios-state" data-ok=${b.status === 'ok' ? '1' : '0'}>${systemVerdict(b)}</span>
      </div>
      <div class="gcs-bios-label">Copy to</div>
      <div class="gcs-bios-path">${b.dir}</div>
      <div class="gcs-bios-files">
        ${asList(b.files).map((f) => {
          const v = fileVerdict(f)
          return html`<div key=${f.path || f.file} class="gcs-bios-file">
            <div class="gcs-bios-file-l">
              <span class="gcs-bios-fname">${f.any_file ? 'Any image in this folder' : f.file}</span>
              <span class="gcs-bios-fstate" data-tone=${v.tone} data-ok=${v.tone === 'ok' ? '1' : '0'}>${v.text}</span>
            </div>
            ${f.note ? html`<div class="gcs-bios-note">${f.note}</div>` : null}
            ${f.status === 'mismatch' && f.expected_md5
              ? html`<div class="gcs-bios-note gcs-bios-md5">Expected MD5 ${f.expected_md5}, found ${f.actual_md5}</div>`
              : null}
          </div>`
        })}
      </div>
    </div>`
  }

  /** `asked`: '' | 'confirm' | 'sent', for the file under the cursor. */
  function Dropped({ r, folder, asked }) {
    const v = droppedVerdict(r)
    return html`<div class="gcs-bios-detail">
      <div class="gcs-bios-dhead">
        <span class="gcs-bios-dname">${r.file}</span>
        <span class="gcs-bios-fstate" data-tone=${v.tone}>${v.text}</span>
      </div>
      <div class="gcs-bios-note">${droppedDetail(r)}</div>
      ${r.outcome === 'kept' ? html`<div class="gcs-bios-choice" role="status">
        <${PadHints} text=${CHOICE[asked]} />
      </div>` : null}
      <div class="gcs-bios-label">Dropped in</div>
      <div class="gcs-bios-path">${folder}</div>
    </div>`
  }

  return ({ active, onLeave, onLeft }) => {
    const [consoles, setConsoles] = useState([])
    const [folder, setFolder] = useState({ path: '', rows: [] })
    const [idx, setIdx] = useState(0)
    const [state, setState] = useState('loading')
    const [asked, setAsked] = useState('')

    useEffect(() => {
      const load = () => {
        sdk.api.bios.list()
          .then((r) => { setConsoles(biosRows(r)); setState('ready') })
          .catch(() => setState('failed'))
        sdk.api.bios.folder()
          .then((f) => { setFolder({ path: f.path, rows: droppedRows(f.rows) }); setAsked('') })
          .catch(() => {})
      }
      load()
      return sdk.system.onWsEvent('bios:filed', load)
    }, [])

    const rows = [...consoles, ...folder.rows]
    useEffect(() => { setAsked('') }, [idx])
    const confirm = () => {
      const r = rows[idx]
      if (!r || r.outcome !== 'kept' || asked === 'sent') return
      sdk.system.playSound('confirm')
      if (!asked) { setAsked('confirm'); return }
      setAsked('sent')
      sdk.api.bios.useDropped(r.file).catch(() => setAsked(''))
    }
    const confirmRef = useRef(confirm)
    confirmRef.current = confirm

    const mainRef = useRef(null)
    useEffect(() => {
      if (active) follow(mainRef.current?.querySelector('.gcs-bios[data-on="1"]'), idx === 0)
    }, [idx, active, rows.length])

    const ref = useRef(rows.length)
    useEffect(() => { ref.current = rows.length }, [rows.length])

    // The cursor picks what the detail shows. ← and ○ leave.
    useEffect(() => {
      if (!active) return
      const len = () => Math.max(1, ref.current)
      const offs = [
        sdk.input.onGp('gp:dpad-up', () => {
          sdk.system.playSound('move'); setIdx((i) => (i - 1 + len()) % len())
        }),
        sdk.input.onGp('gp:dpad-down', () => {
          sdk.system.playSound('move'); setIdx((i) => (i + 1) % len())
        }),
        sdk.input.onGp('gp:confirm', () => confirmRef.current()),
        sdk.input.onGp('gp:dpad-left', onLeft || onLeave),
        sdk.input.onGp('gp:back', onLeave),
      ]
      return () => offs.forEach((off) => off())
    }, [active, onLeave])

    const ready = consoles.filter((r) => r.status === 'ok').length
    const at = Math.min(idx, rows.length - 1)
    const shown = rows[at]
    const item = (i, key, tone, name, text) => html`
      <div key=${key} role="listitem" class="gcs-bios" data-on=${active && at === i ? '1' : '0'}
           data-sel=${at === i ? '1' : '0'} onClick=${() => setIdx(i)}>
        <span class="gcs-bios-dot" data-ok=${tone === 'ok' ? '1' : '0'} data-tone=${tone}></span>
        <span class="gcs-bios-name">${name}</span>
        <span class="gcs-bios-state" data-ok=${tone === 'ok' ? '1' : '0'} data-tone=${tone}>${text}</span>
      </div>`

    return html`
      <section class="gcs-set-main" ref=${mainRef} data-zone=${active ? 'on' : 'off'}>
        <div class="gcs-set-h-row">
          <div class="gcs-set-h">BIOS & system files</div>
          ${consoles.length ? html`<div class="gcs-wifi-state">${ready}/${consoles.length} READY</div>` : null}
        </div>
        <p class="gcs-set-sub">
          Copy your BIOS, firmware and key files into ${folder.path ? html`<b>${folder.path}</b>` : 'the bios folder'}:
          GameCore recognises each one and puts it in its place. Nothing is downloaded here.
        </p>

        ${state === 'failed' ? html`<div class="gcs-wifi-msg">Could not read the BIOS report.</div>` : null}
        ${state === 'ready' && !rows.length
          ? html`<div class="gcs-wifi-msg">No console installed on this box needs a BIOS file.</div>` : null}

        ${rows.length ? html`<div class="gcs-bios-split">
          <div class="gcs-bios-list" role="list">
            ${consoles.map((b, i) => item(i, b.id, b.status === 'ok' ? 'ok' : 'bad', b.label, systemVerdict(b)))}
            ${folder.rows.length ? html`<div class="gcs-bios-label" role="presentation">In the bios folder</div>` : null}
            ${folder.rows.map((r, n) => {
              const v = droppedVerdict(r)
              return item(consoles.length + n, `${n} ${r.file}`, v.tone, r.file, v.text)
            })}
          </div>
          ${!shown ? null : shown.outcome
            ? html`<${Dropped} r=${shown} folder=${folder.path} asked=${asked} />`
            : html`<${Detail} b=${shown} />`}
        </div>` : null}
      </section>`
  }
}
