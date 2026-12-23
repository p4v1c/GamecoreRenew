import { useState, useEffect, useRef } from 'react'
import { Overlay, BackHeader } from '../../ui'
import { api, type BiosSystem, type BiosFile, type BiosFolder } from '../../../api'
import { onGp } from '../../../hooks/useGamepad'
import { onWsEvent } from '../../../hooks/useWebSocket'
import { useSubPageGamepad } from './useSubPageGamepad'
import { PadHints } from '../../../lib/padKey'
import { biosRows, CHOICE, droppedDetail, droppedRows, droppedVerdict } from '../../../settings/bios'

/**
 * Settings → BIOS: what this box still needs, and what became of each dropped file.
 * Only consoles installed on this box are listed (`biosRows`).
 *
 *  · Absent and wrong-md5 are different rows — different fixes.
 *  · The full destination path on THIS box is shown, ready for an scp.
 *  · Optional files (regional firmwares, per-title keys) are amber and never
 *    change a system's verdict.
 *  · Then a row per file found in the bios folder, where the owner drops
 *    everything. ✕ twice on a kept one puts it in place of the other.
 *
 * Never a link to a BIOS, firmware or key: the project's legal line, held by
 * backend/tests/test_bios.py.
 */

const ACCENT = 'var(--gc-accent, #b8501b)'
const GOOD = '#4ade80'
const BAD = '#f87171'
const WARN = '#fbbf24'

const TONES = { ok: GOOD, bad: BAD, quiet: WARN }

const card = (on: boolean) => ({
  padding: '14px 18px', borderRadius: 12, marginBottom: 10,
  background: on ? `color-mix(in srgb, ${ACCENT} 15%, transparent)` : 'rgba(255,255,255,0.04)',
  border: on ? `1px solid color-mix(in srgb, ${ACCENT} 40%, transparent)` : '1px solid rgba(255,255,255,0.07)',
})

/** Colour and words for one file's line — required decides the severity. */
function fileTone(f: BiosFile): { colour: string; text: string } {
  if (f.status === 'ok') {
    return { colour: GOOD, text: f.verified ? 'present, MD5 checked' : 'present' }
  }
  if (f.status === 'mismatch') {
    return { colour: f.required ? BAD : WARN, text: 'wrong md5' }
  }
  return { colour: f.required ? BAD : WARN, text: f.required ? 'missing' : 'optional, not present' }
}

function systemTone(s: BiosSystem): { colour: string; text: string } {
  if (s.status === 'absent') return { colour: BAD, text: 'file missing' }
  if (s.status === 'mismatch') return { colour: BAD, text: 'file does not match' }
  return { colour: GOOD, text: 'ready' }
}

export function BiosPage({ onClose, onBack }: { onClose: () => void; onBack: () => void }) {
  const [rows, setRows] = useState<BiosSystem[]>([])
  const [error, setError] = useState(false)
  const [focus, setFocus] = useState(0)
  const refs = useRef<(HTMLDivElement | null)[]>([])
  const [folder, setFolder] = useState<BiosFolder>({ path: '', rows: [] })
  const [asked, setAsked] = useState<keyof typeof CHOICE>('')
  const count = useRef(0)
  useEffect(() => { count.current = rows.length + folder.rows.length }, [rows, folder])

  useEffect(() => {
    const load = () => {
      api.bios.list().then(r => { setRows(biosRows(r)); setError(false) }).catch(() => setError(true))
      api.bios.folder()
        .then(f => { setFolder({ path: f.path, rows: droppedRows(f.rows) }); setAsked('') })
        .catch(() => {})
    }
    load()
    return onWsEvent('bios:filed', load)
  }, [])

  const dropped = folder.rows[focus - rows.length]
  useEffect(() => { setAsked('') }, [focus])
  const confirm = useRef(() => {})
  useEffect(() => {
    confirm.current = () => {
      if (dropped?.outcome !== 'kept' || asked === 'sent') return
      if (!asked) { setAsked('confirm'); return }
      setAsked('sent')
      api.bios.useDropped(dropped.file).catch(() => setAsked(''))
    }
  }, [dropped, asked])

  useSubPageGamepad(onBack, onClose)

  useEffect(() => {
    const offs = [
      onGp('gp:confirm', () => confirm.current()),
      onGp('gp:dpad-up', () => setFocus(i => Math.max(0, i - 1))),
      onGp('gp:dpad-down', () => setFocus(i => Math.min(Math.max(0, count.current - 1), i + 1))),
    ]
    return () => offs.forEach(o => o())
  }, [])

  // The list is longer than a television screen, and a highlight the scroll
  // container knows nothing about is a cursor steered off-screen.
  useEffect(() => {
    refs.current[focus]?.scrollIntoView({ block: 'nearest' })
  }, [focus])

  const broken = rows.filter(s => s.status !== 'ok')

  return (
    <Overlay onClose={onClose}>
      <BackHeader label="BIOS & system files" onBack={onBack} />

      <div style={{ fontSize: 15, color: 'var(--gc-ink-3)', marginBottom: 14, lineHeight: 1.5 }}>
        {error
          ? 'Could not read the BIOS status.'
          : broken.length === 0
            ? 'Every system file this box needs is in place.'
            : `${broken.length} console${broken.length > 1 ? 's need' : ' needs'} a file.`}
        {folder.path && ` Copy your BIOS, firmware and key files into ${folder.path}: GameCore puts each one in its place. Nothing is downloaded here.`}
      </div>

      {rows.map((s, i) => {
        const tone = systemTone(s)
        return (
          <div
            key={s.id}
            ref={el => { refs.current[i] = el }}
            style={card(focus === i)}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <span style={{ width: 9, height: 9, borderRadius: '50%', background: tone.colour, flexShrink: 0 }} />
              <div style={{ fontSize: 15, fontWeight: 600, color: '#fff', flex: 1 }}>{s.label}</div>
              <div style={{ fontSize: 15, color: tone.colour, fontWeight: 600 }}>{tone.text}</div>
            </div>

            <div style={{
              fontSize: 14, color: 'var(--gc-ink-3)', marginTop: 6,
              fontFamily: 'monospace', wordBreak: 'break-all',
            }}>
              {s.dir}
            </div>

            {s.files.map(f => {
              const ft = fileTone(f)
              return (
                <div key={f.file || '(any)'} style={{ marginTop: 8, paddingLeft: 21 }}>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'baseline' }}>
                    <span style={{
                      fontSize: 15, fontFamily: 'monospace', color: '#fff', wordBreak: 'break-all',
                    }}>
                      {/* An emulator that scans its directory pins no name, and
                          the screen must not invent one — the pack's note is
                          what says which images that emulator accepts. */}
                      {f.file || 'any image in this directory'}
                    </span>
                    <span style={{ fontSize: 14, color: ft.colour, fontWeight: 600, whiteSpace: 'nowrap' }}>
                      {ft.text}
                    </span>
                  </div>
                  <div style={{ fontSize: 14, color: 'var(--gc-ink-3)', marginTop: 2, lineHeight: 1.4 }}>
                    {f.note}
                  </div>
                  {f.status === 'mismatch' && (
                    // The hash they have, so support does not have to ask them
                    // to run md5sum over SSH to learn which dump this is.
                    <div style={{ fontSize: 14, color: 'var(--gc-ink-3)', marginTop: 3, fontFamily: 'monospace' }}>
                      expected {f.expected_md5}, found {f.actual_md5}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )
      })}

      {folder.rows.length > 0 && (
        <div style={{ fontSize: 15, fontWeight: 600, color: 'var(--gc-ink-3)', margin: '18px 0 8px' }}>In the bios folder</div>
      )}
      {folder.rows.map((r, n) => {
        const i = rows.length + n
        const verdict = droppedVerdict(r)
        return (
          <div key={`${n} ${r.file}`} ref={el => { refs.current[i] = el }} style={card(focus === i)}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div style={{ fontSize: 15, fontWeight: 600, color: '#fff', flex: 1, wordBreak: 'break-all' }}>{r.file}</div>
              <div style={{ fontSize: 15, color: TONES[verdict.tone], fontWeight: 600, whiteSpace: 'nowrap' }}>{verdict.text}</div>
            </div>
            <div style={{ fontSize: 14, color: 'var(--gc-ink-3)', marginTop: 6, lineHeight: 1.4 }}>{droppedDetail(r)}</div>
            {r.outcome === 'kept' && focus === i && (
              <div role="status" style={{ fontSize: 15, fontWeight: 600, color: '#fff', marginTop: 8 }}>
                <PadHints text={CHOICE[asked]} />
              </div>
            )}
          </div>
        )
      })}

      {!error && rows.length === 0 && (
        <div style={{ fontSize: 15, color: 'var(--gc-ink-3)', textAlign: 'center', padding: 20 }}>
          No console installed on this box needs a BIOS file.
        </div>
      )}

      <div style={{ marginTop: 12, textAlign: 'center', fontSize: 14, color: 'var(--gc-ink-3)', }}>
        <PadHints text="↑↓ Scroll · ○ Back" />
      </div>
    </Overlay>
  )
}
