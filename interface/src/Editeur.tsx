// CodeMirror, chargé à la première modification seulement.
import { useEffect, useRef } from 'react'
import { EditorView, keymap, drawSelection, highlightActiveLine, lineNumbers } from '@codemirror/view'
import { EditorState } from '@codemirror/state'
import { history, defaultKeymap, historyKeymap, indentWithTab } from '@codemirror/commands'
import { markdown } from '@codemirror/lang-markdown'
import { html } from '@codemirror/lang-html'
import { css } from '@codemirror/lang-css'
import { javascript } from '@codemirror/lang-javascript'
import { json } from '@codemirror/lang-json'
import { python } from '@codemirror/lang-python'
import { HighlightStyle, bracketMatching, indentOnInput, syntaxHighlighting } from '@codemirror/language'
import { search, searchKeymap } from '@codemirror/search'
import { tags as t } from '@lezer/highlight'

const couleurs = HighlightStyle.define([
  { tag: t.heading1, fontSize: '1.45em', fontWeight: '650' }, { tag: t.heading2, fontSize: '1.2em', fontWeight: '650' }, { tag: t.heading, fontWeight: '650' },
  { tag: t.strong, fontWeight: '700' }, { tag: t.emphasis, fontStyle: 'italic' }, { tag: t.strikethrough, textDecoration: 'line-through' },
  { tag: [t.link, t.url], color: 'var(--action)' }, { tag: [t.processingInstruction, t.comment, t.meta], color: 'var(--encre-3)' },
  { tag: [t.keyword, t.tagName, t.operatorKeyword], color: 'var(--action)', fontWeight: '600' }, { tag: [t.string, t.attributeValue], color: 'var(--ok)' },
  { tag: [t.number, t.bool, t.null], color: 'var(--or)' }, { tag: [t.attributeName, t.propertyName], color: 'var(--or-encre)' }, { tag: t.monospace, fontFamily: 'var(--mono)', fontSize: '.92em' },
])
const phrases = EditorState.phrases.of({ Find: 'Chercher', Replace: 'Remplacer', next: 'suivant', previous: 'précédent', all: 'tout', 'match case': 'casse', 'by word': 'mot entier', regexp: 'expression', replace: 'remplacer', 'replace all': 'tout remplacer', close: 'fermer' })
const langage = (ext: string) => {
  if (ext === 'md') return markdown({ extensions: [{ remove: ['SetextHeading'] }] }) // les propriétés d'en-tête ne sont pas un titre
  if (['html', 'htm', 'xhtml', 'xml', 'vue', 'svelte', 'astro', 'php', 'svg'].includes(ext)) return html()
  if (['css', 'scss', 'sass', 'less'].includes(ext)) return css()
  if (['js', 'mjs', 'cjs', 'jsx', 'ts', 'tsx'].includes(ext)) return javascript({ jsx: /x$/.test(ext) || ext === 'js', typescript: ext.startsWith('t') })
  if (ext === 'json' || ext === 'webmanifest') return json()
  return ext === 'py' ? python() : []
}
export default function Editeur({ texte, ext, plie, nom, onChange, onSave }: { texte: string; ext: string; plie: boolean; nom: string; onChange: (s: string) => void; onSave: () => void }) {
  const hote = useRef<HTMLDivElement>(null), refs = useRef({ onChange, onSave })
  refs.current = { onChange, onSave }
  const prose = ext === 'md' || ext === 'txt'
  useEffect(() => {
    const enregistrer = () => { refs.current.onSave(); return true }
    const v = new EditorView({
      parent: hote.current!,
      state: EditorState.create({
        doc: texte,
        extensions: [history(), drawSelection(), search({ top: true }), phrases, langage(ext), syntaxHighlighting(couleurs), indentOnInput(), prose ? [] : [lineNumbers(), highlightActiveLine(), bracketMatching()], plie ? EditorView.lineWrapping : [],
          EditorView.contentAttributes.of({ 'aria-label': nom, spellcheck: String(prose), autocorrect: 'off' }),
          keymap.of([{ key: 'Mod-Enter', run: enregistrer }, ...searchKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab]),
          EditorView.updateListener.of((u) => { if (u.docChanged) refs.current.onChange(u.state.doc.toString()) })],
      }),
    })
    // Le curseur se place après les propriétés : taper d'emblée devant « --- » leur ferait perdre leur sens.
    const tete = /^---\n[\s\S]*?\n---\n?\n*/.exec(v.state.doc.toString())
    if (tete) v.dispatch({ selection: { anchor: tete[0].length } })
    v.focus()
    return () => v.destroy()
  }, []) // eslint-disable-line
  return <div ref={hote} className={`h-full min-h-0 ${prose ? 'prose' : 'code'}`} />
}
