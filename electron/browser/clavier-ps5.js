/* Clavier virtuel autonome pour le renderer. API publique : open(), move(), press(), isOpen. */
(() => {
  if (customElements.get('clavier-ps5')) return;

  const paths = {
    shift:'<path d="M3 11 12 2l9 9h-5v10H8V11z"/><path d="M12 7v11"/>',
    erase:'<path fill="currentColor" stroke="none" d="M8 5h14v14H8L1 12z"/><path stroke="#333" d="m11 9 6 6m0-6-6 6"/>',
    space:'<path stroke-width="2.8" d="M2 9v5h20V9"/>',
    left:'<path fill="currentColor" d="m15 6-7 6 7 6z"/>',
    right:'<path fill="currentColor" d="m9 6 7 6-7 6z"/>',
    more:'<g fill="currentColor" stroke="none"><circle cx="4" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="20" cy="12" r="2"/></g>',
    motion:'<path d="m2 8 5-5 5 5-5 5z"/><path fill="currentColor" d="M11 12c2 1 4 1 6 0 2-1 3 .5 4 2l1 5c0 2-1.6 2-3 0l-2-2h-4l-2 2c-1.5 2-3 2-3 0l1-5z"/>',
    mic:'<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-4 0h8"/>'
  };
  const lower = ['1234567890é@','azertyuiopè#',"qsdfghjkl'ù/",'wxcvbnm,.?àç'];
  const symbols = ['1234567890@#','!?.,:;_-+*/=',"()[]{}<>«»&%",['€','$','£','¥','§','°','©','®','~','^','|',String.fromCharCode(92)]];
  const accents = ['àâäæéèêëîïôö','œùûüÿçñáíóúã','ÀÂÄÆÉÈÊËÎÏÔÖ','ŒÙÛÜŸÇÑÁÍÓÚÃ'];
  const words = 'avec adresse aide aller application après au aux autre avoir bon bonjour bonne ce cette clavier comment dans de des du écran en et est faire français image images internet je jeu jeux la le les lien ma manette merci mon navigateur navigation nous pad page par pas playstation pour pourquoi prochain recherche rechercher résultats sans site sur système texte un une votre web'.split(' ');
  const css = `
:host{color-scheme:dark;font:400 16px/1.3 "Segoe UI",Roboto,Arial,sans-serif}
*,*::before,*::after{box-sizing:border-box}
dialog{position:fixed;inset:auto;margin:0;padding:0;width:clamp(530px,48.5vw,1100px);max-width:calc(100vw - 12px);max-height:calc(100dvh - 12px);border:0;border-radius:0;color:#fafafa;background:transparent;overflow:auto;font:inherit;container-type:inline-size}
dialog::backdrop{background:transparent}
.field{background:#242426;padding:0 2.4%;border-bottom:1px solid #838386}
input{display:block;width:100%;margin:0;border:0;outline:0;background:transparent;color:inherit;font:inherit;font-size:3.55cqw;padding:1.55cqw 0;caret-color:white}
input::placeholder{color:#c8c8c8}
dialog[data-mirror] .field{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);padding:0}
.panel{background:rgba(9,10,12,.979)}
.suggestions{height:7.55cqw;display:flex;align-items:stretch;background:rgba(255,255,255,.065);overflow:hidden}
.grid{padding:0 3.4%;display:grid}
.row{display:flex;align-items:stretch}
.key{appearance:none;position:relative;display:flex;align-items:center;justify-content:center;flex:1 1 0;min-width:0;margin:0;padding:0;border:0;border-radius:0;background:transparent;color:inherit;font:400 3.55cqw/1 "Segoe UI",Roboto,Arial,sans-serif;cursor:pointer;touch-action:manipulation;user-select:none;outline:0}
.grid .key{height:7.2cqw}
.key:hover{background:#ffffff12}.key[disabled]{color:#a5a5a5;cursor:default}
.key.current,.key:focus-visible{z-index:1;background:#ffffff0b}
.key.current::after,.key:focus-visible::after{content:"";position:absolute;inset:1px;border:clamp(2px,.38cqw,4px) solid #f4f4f5;border-radius:.65cqw;box-shadow:0 0 0 1px #050506;pointer-events:none}
.key.current{font-weight:650}
.controls{background:#303032;display:grid;grid-template-columns:repeat(60,minmax(0,1fr));border-top:1px solid #111}
.controls .key{height:6.25cqw;border-right:1px solid #18181a;border-bottom:1px solid #151517;font-size:3.1cqw;font-weight:550}
.controls .mode{border-right:0;font-weight:400}.controls .mode[aria-pressed=true]{font-weight:700}
.mode[aria-pressed=true]::before{content:"";position:absolute;bottom:.22cqw;left:2%;right:2%;height:.38cqw;background:#e6e6e7}
.key svg{width:3.55cqw;height:3.55cqw}.key[data-action="space"] svg{width:5cqw}
.key sup{position:absolute;right:.45cqw;top:.3cqw;font:600 1.6cqw/1 "Segoe UI",Arial,sans-serif;color:#eee}
.suggestions .key,.options .key{font-size:2.9cqw;padding:0 1cqw;overflow:hidden;text-overflow:ellipsis}
.options{display:flex;min-height:6.5cqw;background:#363639;border-bottom:1px solid #171719}
[hidden]{display:none!important}
@media(max-width:560px){dialog{width:calc(100vw - 12px)}.key{font-size:max(15px,3.55cqw)}.grid .key{height:max(29px,7.2cqw)}.controls .key{height:max(29px,6.25cqw);font-size:max(12px,3.1cqw)}.key sup{font-size:max(8px,1.6cqw)}}
@media(forced-colors:active){.key.current::after{border-color:Highlight}}
`;
  class ClavierPS5 extends HTMLElement {
    constructor() {
      super();
      const root = this.attachShadow({mode:'open'});
      root.innerHTML = '<style>'+css+'</style><dialog aria-label="Clavier virtuel"><div class="field"><input aria-label="Texte à saisir" autocomplete="off" spellcheck="false"></div><div class="panel"><div class="suggestions" role="group" aria-label="Suggestions"></div><div class="grid" role="group" aria-label="Touches AZERTY"></div><div class="options" hidden></div><div class="controls"></div></div></dialog>';
      this.dialog = root.querySelector('dialog');
      this.field = root.querySelector('input');
      this.rows = root.querySelector('.grid');
      this.dialog.addEventListener('cancel',e=>{e.preventDefault();this.press('cancel');});
      this.dialog.addEventListener('keydown',e=>this.onKey(e));
      this.dialog.addEventListener('click',e=>{
        const key=e.target.closest('button');
        if(key && !key.disabled){this.select(key);this.press();}
      });
      this.field.addEventListener('input',()=>{
        this.predict();
        this.emit('input',{value:this.field.value});
      });
      this.onResize=()=>this.place();
    }

    get isOpen(){return this.dialog.open;}

    open({value='', title='Clavier virtuel', placeholder='Saisissez votre texte…', anchor=null, mirror=false, type='text', motion=false, dictation=false}={}) {
      if(this.isOpen) return;
      this.layout='abc'; this.upper=false;
      this.anchor=anchor;
      this.motion=motion; this.dictation=dictation;
      this.dialog.toggleAttribute('data-mirror',mirror && !!anchor);
      this.dialog.setAttribute('aria-label',title);
      this.field.type=type==='password'?'password':'text';
      this.field.tabIndex=mirror && anchor?-1:0;
      this.field.value=value;
      this.field.placeholder=placeholder;
      this.shadowRoot.querySelector('.options').hidden=true;
      this.draw();
      this.dialog.showModal();
      this.field.setSelectionRange(this.field.value.length,this.field.value.length);
      this.predict();
      this.place();
      window.addEventListener('resize',this.onResize);
      this.select(this.rows.children[1].firstElementChild);
    }

    disconnectedCallback(){window.removeEventListener('resize',this.onResize);}

    place(){
      if(!this.isOpen) return;
      const rect=this.anchor?.getBoundingClientRect?.() || this.anchor;
      const {width,height}=this.dialog.getBoundingClientRect();
      let x=rect?.left ?? (innerWidth-width)/2;
      let y=rect?.bottom ?? innerHeight*.18;
      if(rect && y+height>innerHeight-6 && rect.top-height>=6) y=rect.top-height;
      this.dialog.style.left=Math.max(6,Math.min(x,innerWidth-width-6))+'px';
      this.dialog.style.top=Math.max(6,Math.min(y,innerHeight-height-6))+'px';
    }

    button(action,text,label,graphic,hint,span){
      const key=document.createElement('button');
      key.className='key';key.type='button';key.tabIndex=-1;
      key.dataset.action=action;key.dataset.value=text;
      if(graphic) key.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+paths[graphic]+'</svg>';
      else key.textContent=text;
      key.setAttribute('aria-label',label || text);
      if(hint){
        const shortcut=document.createElement('sup');
        shortcut.setAttribute('aria-hidden','true');shortcut.textContent=hint;key.append(shortcut);
      }
      if(span) key.style.gridColumn='span '+span;
      return key;
    }

    draw(){
      const layout=this.layout==='abc'?lower:this.layout==='symbols'?symbols:accents;
      this.rows.replaceChildren(...layout.map(chars=>{
        const row=document.createElement('div');row.className='row';
        for(const letter of chars){
          const value=this.upper && this.layout==='abc'?letter.toLocaleUpperCase('fr'):letter;
          row.append(this.button('type',value));
        }
        return row;
      }));
      const controls=this.shadowRoot.querySelector('.controls');
      const specs=[
        ['shift','','Majuscules','shift','L2',16],
        ['abc','ABC','Lettres',null,'',8],['symbols','@#:','Chiffres et symboles',null,'',8],['accents','à','Caractères accentués',null,'R3',8],
        ['space','','Espace','space','△',10],['erase','','Effacer','erase','□',10],
        ['previous','','Curseur vers la gauche','left','L1',8],['next','','Curseur vers la droite','right','R1',8],
        ['options','','Options de saisie','more','',9],['motion','','Saisie par mouvements','motion','L3+R3',9],
        ['dictation','','Dictée vocale','mic','',6],['submit','Terminé','Terminer',null,'R2',20]
      ];
      controls.replaceChildren(...specs.map(spec=>{
        const key=this.button(...spec), action=spec[0];
        if(['abc','symbols','accents'].includes(action)){
          key.classList.add('mode');key.setAttribute('aria-pressed',String(action===this.layout));
        }
        if(action==='shift') key.setAttribute('aria-pressed',String(this.upper));
        key.disabled=(action==='motion' && !this.motion) || (action==='dictation' && !this.dictation);
        return key;
      }));
      this.shadowRoot.querySelector('.options').replaceChildren(this.button('clear','Tout effacer'),this.button('selectAll','Tout sélectionner'),this.button('cancel','Annuler'));
    }

    predict(){
      const prefix=this.field.value.slice(0,this.field.selectionStart).match(/[\p{L}]+$/u)?.[0] || '';
      const matches=prefix && this.field.type!=='password'?words.filter(w=>w.startsWith(prefix.toLocaleLowerCase('fr')) && w!==prefix.toLocaleLowerCase('fr')).slice(0,5):[];
      this.shadowRoot.querySelector('.suggestions').replaceChildren(...matches.map(word=>this.button('complete',word)));
    }

    select(key){
      if(this.active){this.active.classList.remove('current');this.active.tabIndex=-1;}
      this.active=key;key.classList.add('current');key.tabIndex=0;
      key.focus({preventScroll:true});
    }

    move(direction){
      if(!this.isOpen || !['left','right','up','down'].includes(direction)) return;
      const current=this.active.getBoundingClientRect();
      const horizontal=direction==='left' || direction==='right';
      const center=r=>[r.left+r.width/2,r.top+r.height/2];
      const [x,y]=center(current);
      const sign=direction==='up' || direction==='left'?-1:1;
      let best=null, nearest=Infinity, offset=Infinity;
      for(const key of this.dialog.querySelectorAll('button:not(:disabled)')){
        if(key===this.active || !key.getClientRects().length) continue;
        const [cx,cy]=center(key.getBoundingClientRect());
        const ahead=(horizontal?cx-x:cy-y)*sign;
        const across=Math.abs(horizontal?cy-y:cx-x);
        if(ahead<1 || (horizontal && across>1)) continue;
        if(ahead<nearest-1 || (Math.abs(ahead-nearest)<1 && across<offset)){
          nearest=ahead;offset=across;best=key;
        }
      }
      if(best) this.select(best);
    }

    edit(text,erase=false){
      const f=this.field;
      let start=f.selectionStart;
      let end=f.selectionEnd;
      if(erase && start===end && start>0){
        const prefix=f.value.slice(0,start);
        if(typeof Intl.Segmenter==='function'){
          const cluster=new Intl.Segmenter('fr',{granularity:'grapheme'}).segment(f.value).containing(start-1);
          start=cluster.index;
          end=start+cluster.segment.length;
        }else{start-=[...prefix].pop().length;}
      }
      if(start===end && !text) return;
      f.setRangeText(text,start,end,'end');
      f.dispatchEvent(new Event('input',{bubbles:true}));
    }

    press(action='select'){
      if(!this.isOpen) return;
      if(action==='select') action=this.active.dataset.action;
      if(action==='submit' || action==='cancel'){
        const detail={reason:action,value:this.field.value};
        window.removeEventListener('resize',this.onResize);
        this.dialog.close();
        this.emit(action,detail);this.emit('close',detail);
      }else if(['abc','symbols','accents','shift','cycle'].includes(action)){
        const keys=[...this.dialog.querySelectorAll('.grid button,.controls button')];
        const index=Math.max(0,keys.indexOf(this.active));
        if(action==='shift'){this.layout='abc';this.upper=!this.upper;}
        else if(action==='cycle'){
          this.layout=({abc:'symbols',symbols:'accents',accents:'abc'})[this.layout];
          this.upper=false;
        }else{this.layout=action;this.upper=false;}
        this.draw();this.select(this.dialog.querySelectorAll('.grid button,.controls button')[index]);
      }else if(action==='options'){
        const options=this.shadowRoot.querySelector('.options');
        options.hidden=!options.hidden;
        if(!options.hidden) this.select(options.firstElementChild);
        this.place();
      }else if(action==='clear' || action==='selectAll'){
        this.field.select();
        if(action==='clear') this.edit('');
        this.shadowRoot.querySelector('.options').hidden=true;
        this.select(this.rows.children[1].firstElementChild);this.place();
      }else if(action==='previous' || action==='next'){
        const f=this.field, forward=action==='next';
        let pos=forward?f.selectionEnd:f.selectionStart;
        if(f.selectionStart===f.selectionEnd){
          const chars=forward?[...f.value.slice(pos)]:[...f.value.slice(0,pos)];
          pos+=forward?(chars[0]?.length || 0):-(chars.at(-1)?.length || 0);
        }
        f.setSelectionRange(pos,pos);this.predict();
      }else if(action==='complete'){
        const word=this.active.dataset.value, f=this.field;
        const prefix=f.value.slice(0,f.selectionStart).match(/[\p{L}]+$/u)?.[0] || '';
        f.setSelectionRange(f.selectionStart-prefix.length,f.selectionEnd);
        this.select(this.rows.children[1].firstElementChild);this.edit(word+' ');
      }else if(action==='motion' || action==='dictation'){
        if(this[action]) this.emit(action,{});
      }else if(action==='erase') this.edit('',true);
      else if(action==='space') this.edit(' ');
      else if(action==='type') this.edit(this.active.dataset.value);
    }

    onKey(e){
      if(e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
      if(e.key==='Escape'){e.preventDefault();e.stopPropagation();this.press('cancel');return;}
      if(e.target===this.field){
        if(e.key==='Enter'){e.preventDefault();this.press('submit');}
        if(e.key==='ArrowDown'){e.preventDefault();this.select(this.active);}
        return;
      }
      const directions={ArrowLeft:'left',ArrowRight:'right',ArrowUp:'up',ArrowDown:'down'};
      if(directions[e.key]){e.preventDefault();this.move(directions[e.key]);}
      else if(e.key==='Backspace'){e.preventDefault();this.press('erase');}
      else if(e.key.length===1 && e.key!==' '){e.preventDefault();this.edit(e.key);}
    }

    emit(event,detail){this.dispatchEvent(new CustomEvent('ps5-'+event,{detail,bubbles:true,composed:true}));}
  }
  customElements.define('clavier-ps5',ClavierPS5);
})();
