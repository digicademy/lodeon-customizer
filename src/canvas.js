// Canvas positions belong to this browser. Only the graph vocabulary goes into the package.
(() => {
  const $ = id => document.getElementById(id);
  const state = JSON.parse($("graph-canvas").dataset.state);
  const el = (tag, css, text) => {
    const node = document.createElement(tag);
    if (css) node.className = css;
    if (text) node.textContent = text;
    return node;
  };
  const button = (label, css, fn) => {
    const b = el("button", css, label);
    b.type = "button"; b.onclick = fn;
    return b;
  };
  const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
  let vocabulary = {classes:[],properties:[]};
  let profile = state.profile, examples = {}, selected, pending, dirty = false, busy = false;
  let stagedEndpoint, pendingOrigin;
  const suggestedTargets=new Map();
  let zoom = 1, positions = {}, included = new Set(), expanded = new Set();
  let nodes = new Map(), sockets = new Map(), gesture, previewRevision, method = "POST";
  const coordinateKey = () => "lodeon-graph-layout:" + state.storage + ":" + state.key;
  const fieldsFor = id => profile.properties.filter(p => p.source === "*" || [].concat(p.source).includes(id));
  const term = id => profile.classes.find(c => c.id === id);
  const caption = item => item.label || item.id;
  const point = event => {
    const r = $("paper").getBoundingClientRect();
    return {x:(event.clientX-r.left)/zoom, y:(event.clientY-r.top)/zoom};
  };
  function status(text, error = false) {
    const box = $("canvas-status");
    box.hidden = !text; box.className = error ? "feedback error" : "feedback"; box.textContent = text;
  }
  function mark() {
    dirty = true; $("save-note").textContent = "Unsaved changes";
    $("save-canvas").disabled = busy || !included.size;
  }
  function remember() {
    if (state.key) {
      try {localStorage.setItem(coordinateKey(), JSON.stringify(positions));} catch {}
    }
  }
  async function request(action, data = {}) {
    const result = await fetch(location.pathname, {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action,revision:state.revision,...data}),signal:AbortSignal.timeout(55000)});
    const body = await result.json();
    if (!result.ok) throw Error(body.message || "Could not open this graph.");
    return body;
  }
  function setBusy(value) {
    busy = value; $("create-graph").disabled = value; $("graph-address").readOnly=value;
    $("workbench").inert = value; $("address-only").disabled = value;
    $("graph-canvas").setAttribute("aria-busy",String(value));
  }
  function install(source, sample = {}, restore = false) {
    profile = source; examples = sample; included = new Set(profile.classes.map(c=>c.id));
    positions = {}; expanded.clear(); pending=null; selected=profile.classes[0]?.id;
    if (restore && state.key) {
      try {positions=JSON.parse(localStorage.getItem(coordinateKey())) || {};} catch {}
    }
    $("connect-graph").hidden=!!state.key;
    $("workbench").hidden=false;
    $("graph-options").hidden=!state.key;
    $("connection-settings").href="/graphs/edit/"+encodeURIComponent(state.key);
    $("expert-settings").href="/graphs/details/"+encodeURIComponent(state.key);
    $("ontology-cards").hidden=!state.hasOntologies || !!state.readonly;
    $("field-tray").hidden=!!state.readonly;
    $("build-canvas").hidden=!state.key || !!state.readonly;
    $("build-canvas").textContent=profile.classes.length?"Find cards":"Build canvas from endpoint";
    render();
  }
  function visibleProfile() {
    const result=structuredClone(profile);
    result.classes=result.classes.filter(c=>included.has(c.id));
    result.properties=result.properties.filter(p=>{
      if (p.source!=="*") {
        const ids=[].concat(p.source).filter(id=>included.has(id));
        if (!ids.length) return false;
        if (Array.isArray(p.source)) p.source=ids;
      }
      if(p.target && !included.has(p.target)) delete p.target;
      return true;
    });
    return result;
  }
  async function persist() {
    const result=await request("save",{endpoint:stagedEndpoint || $("graph-address").value,method,draftRevision:previewRevision,profile:visibleProfile()});
    if (result.existing) {location.assign("/graphs/design/"+encodeURIComponent(result.existing));return;}
    state.key=result.key; state.revision=result.revision; state.hasSource=true; dirty=false;
    history.replaceState(null,"","/graphs/design/"+encodeURIComponent(result.key));
    $("connect-graph").hidden=true; $("address-only").hidden=true; $("graph-options").hidden=false;
    $("build-canvas").hidden=false;$("build-canvas").textContent="Find cards";
    $("connection-settings").href="/graphs/edit/"+encodeURIComponent(result.key);
    $("expert-settings").href="/graphs/details/"+encodeURIComponent(result.key);
    $("save-canvas").disabled=true; $("save-note").textContent="Saved in your local package."; remember();
  }
  async function build() {
    if (busy) return;
    setBusy(true); $("address-only").hidden=true;
    status("Reading a few records and finding their connections…");
    try {
      const data=await request("discover",{endpoint:$("graph-address").value});
      if (data.existing) {
        try {sessionStorage.setItem("lodeon-open-sampled-graph",state.storage+":"+data.existing);} catch {}
        location.assign("/graphs/design/"+encodeURIComponent(data.existing));return;
      }
      previewRevision=data.draftRevision; method=data.method; stagedEndpoint=$("graph-address").value;
      if (!data.profile.classes.length) {
        status("Connected. The sample contained no record types to put on the canvas.");
        $("address-only").hidden=!!state.key; return;
      }
      if(state.key && profile.classes.length) {
        const samples=data.profile.classes, props=data.profile.properties;
        vocabulary.classes=samples.map(c=>({...c,fields:props.filter(p=>p.source===c.id).map(p=>({
          ...p, destination:samples.find(t=>t.id===p.target)?.iri, sample:data.examples[p.id]
        }))}));
        vocabulary.properties=props.map(p=>({label:p.label,path:p.path,kind:p.kind}));
        for(const c of profile.classes) {
          const sampled=vocabulary.classes.find(t=>t.iri===expand(c.iri));
          for(const p of fieldsFor(c.id)) {
            const hit=sampled?.fields.find(f=>typeof p.path==="string" && f.path===expand(p.path));
            if(hit) examples[p.id]=hit.sample;
          }
        }
        const available=vocabulary.classes.filter(t=>!profile.classes.some(c=>expand(c.iri)===t.iri)).length;
        render();status(available?available+" more cards in the tray. Drag one in to add its fields.":"Sample refreshed. All sampled cards are already on this canvas.");return;
      }
      $("graph-title").textContent=data.label; install(data.profile,data.examples);
      mark(); await persist();
      status("Graph saved. You can use this sample as it is or rearrange the cards."+
        (data.partial?" Some labels and connections could not be checked.":""));
    } catch(e) {
      status(e.name==="TimeoutError"?"The endpoint did not finish in time. Try again or save the address for later.":e.message,true);
      $("address-only").hidden=!!state.key;
      if(dirty) $("save-canvas").disabled=false;
    } finally {setBusy(false);}
  }
  function select(id, scroll = false) {
    if (!included.has(id)) return;
    selected=id;
    for(const [key,node] of nodes) node.classList.toggle("selected",key===id);
    if(scroll) nodes.get(id)?.scrollIntoView({block:"nearest",inline:"nearest"});
    drawWires();
  }
  function exclude(id) {
    if (state.readonly) return;
    included.delete(id); if(selected===id) selected=included.values().next().value;
    pending=null; mark();render();
  }
  function place(id, position) {
    if(state.readonly) return;
    if(!term(id)) {
      const suggestion=vocabulary.classes.find(t=>t.iri===id);
      if(!suggestion) return;
      id=takeTerm(suggestion);
    }
    if (!included.has(id)) {included.add(id);mark();}
    if(position) positions[id]={x:Math.max(12,position.x-50),y:Math.max(12,position.y-20)};
    selected=id;render();remember();select(id,!position);
  }
  function renderTray() {
    const pattern=$("card-filter").value.toLowerCase();
    $("card-list").replaceChildren();
    for(const c of profile.classes.filter(c=>caption(c).toLowerCase().includes(pattern))) {
      const on=included.has(c.id);
      const row=button((on?"":"＋ ")+c.label,"tray-card",()=>on?select(c.id,true):place(c.id));
      row.setAttribute("aria-label",(on?"Find ":"Add ")+c.label+(on?" on canvas":" on canvas"));
      row.draggable=!state.readonly;
      row.ondragstart=event=>event.dataTransfer.setData("text/x-lodeon-card",c.id);
      $("card-list").append(row);
    }
    for(const t of vocabulary.classes.filter(t=>!profile.classes.some(c=>expand(c.iri)===t.iri) && t.label.toLowerCase().includes(pattern))){
      const row=button("＋ "+t.label,"tray-card",()=>place(t.iri));
      row.draggable=true;row.ondragstart=e=>e.dataTransfer.setData("text/x-lodeon-card",t.iri);
      $("card-list").append(row);
    }
  }
  function nextId(label, entries) {
    const stem="item-"+(label.toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"") || "term");
    let id=stem, i=1;
    while(entries.some(entry=>entry.id===id)) id=stem+"-"+(++i);
    return id;
  }
  function expand(value) {
    const split=value.indexOf(":");
    return split>0 && profile.prefixes[value.slice(0,split)]?profile.prefixes[value.slice(0,split)]+value.slice(split+1):value;
  }
  function takeTerm(t) {
    const c={id:nextId(t.label,profile.classes),label:t.label,iri:t.iri,role:"start"};
    profile.classes.push(c);
    for(const field of t.fields || []) {
      const p={id:nextId(c.id+"-"+field.label,profile.properties),label:field.label,path:field.path,kind:field.kind,source:c.id};
      profile.properties.push(p);
      if(field.destination) suggestedTargets.set(p.id,field.destination);
      if(field.sample) examples[p.id]=field.sample;
    }
    for(const p of profile.properties) {
      const iri=suggestedTargets.get(p.id),target=iri && profile.classes.find(other=>expand(other.iri)===iri);
      if(target) {p.target=target.id;suggestedTargets.delete(p.id);}
    }
    return c.id;
  }
  function fieldOptions() {
    const seen=new Set(), options=[];
    for(const p of [...profile.properties,...vocabulary.properties]) {
      const path=JSON.stringify(p.path);
      if(!seen.has(path)){seen.add(path);options.push(p);}
    }
    return options;
  }
  function addField(id, index) {
    if(!included.has(id) || state.readonly) return;
    const field=fieldOptions()[index];
    if(!field) return;
    if(fieldsFor(id).some(p=>JSON.stringify(p.path)===JSON.stringify(field.path))){
      status(term(id).label+" already has this field.");return;
    }
    const copy=structuredClone(field);
    copy.id=nextId(id+"-"+field.label,profile.properties);copy.source=id;
    profile.properties.push(copy);
    selected=id;expanded.add(id);mark();render();status(field.label+" added to "+term(id).label+".");
  }
  function renderFieldTray() {
    const pattern=$("field-filter").value.toLowerCase();
    $("field-list").replaceChildren();
    fieldOptions().forEach((field,i)=>{
      if(!caption(field).toLowerCase().includes(pattern)) return;
      const choice=button(field.label,"tray-card",()=>addField(selected,i));
      choice.draggable=true;choice.title="Add "+field.label+" to the selected card";
      choice.ondragstart=e=>e.dataTransfer.setData("text/x-lodeon-field",String(i));
      $("field-list").append(choice);
    });
  }
  function connect(id) {
    if (!pending || state.readonly) return;
    const field=profile.properties.find(p=>p.id===pending);
    if (field) {
      const owners=profile.classes.filter(c=>fieldsFor(c.id).includes(field)).map(c=>c.id);
      if(owners.length>1 && field.target!==id) {
        const other=owners.filter(owner=>owner!==pendingOrigin);
        field.source=other.length===1?other[0]:other;
        profile.properties.push({...structuredClone(field),id:nextId(pendingOrigin+"-"+field.label,profile.properties),source:pendingOrigin,target:id});
      }else field.target=id;
      mark();
    }
    pending=null;status("");render();
  }
  function startPort(event,field) {
    if(state.readonly || event.button!==0) return;
    event.preventDefault();event.stopPropagation();
    pending=field.id; pendingOrigin=event.currentTarget.closest("[data-card]").dataset.card; gesture={type:"link", startX:event.clientX,startY:event.clientY, from:event.currentTarget};
    event.currentTarget.setPointerCapture(event.pointerId);
    status("Choose the destination card. Press Escape to cancel.");
  }
  function card(c,index) {
    const node=el("article","graph-card");node.dataset.card=c.id;node.setAttribute("aria-label",c.label);
    const pos=positions[c.id];
    if(!pos || !Number.isFinite(pos.x) || !Number.isFinite(pos.y))
      positions[c.id]={x:30+(index%3)*345,y:32+Math.floor(index/3)*318+(index%3===1?42:0)};
    node.style.left=positions[c.id].x+"px";node.style.top=positions[c.id].y+"px";
    node.classList.toggle("selected",selected===c.id);
    const head=el("header","graph-card-head");
    const handle=button(caption(c),"card-handle",()=>pending?connect(c.id):select(c.id));
    handle.title="Drag to move. Use the arrow keys when focused to move this card.";
    handle.onpointerdown=event=>{
      if(event.button!==0 || pending) return;
      select(c.id); gesture={type:"move",id:c.id,startX:event.clientX,startY:event.clientY,...positions[c.id]};
      handle.setPointerCapture(event.pointerId);
    };
    handle.onkeydown=event=>{
      const step={ArrowUp:[0,-20],ArrowDown:[0,20],ArrowLeft:[-20,0],ArrowRight:[20,0]}[event.key];
      if(step){event.preventDefault();positions[c.id].x=Math.max(0,positions[c.id].x+step[0]);positions[c.id].y=Math.max(0,positions[c.id].y+step[1]);render();remember();nodes.get(c.id).querySelector(".card-handle").focus();}
    };
    head.append(handle);
    if(!state.readonly) {
      const remove=button("−","card-remove",()=>exclude(c.id));remove.ariaLabel="Move "+c.label+" to tray";remove.title=remove.ariaLabel;head.append(remove);
    }
    node.append(head);
    node.ondragover=e=>{
      if(!state.readonly && e.dataTransfer.types.includes("text/x-lodeon-field")){e.preventDefault();node.classList.add("drag-over");}
    };
    node.ondragleave=()=>node.classList.remove("drag-over");
    node.ondrop=e=>{
      if(!e.dataTransfer.types.includes("text/x-lodeon-field")) return;
      e.preventDefault();e.stopPropagation();node.classList.remove("drag-over");
      addField(c.id, Number(e.dataTransfer.getData("text/x-lodeon-field")));
    };
    node.onclick=event=>{if(pending && !event.target.closest("button")) connect(c.id);};
    const all=fieldsFor(c.id);
    // Keep the first view readable and anchor visible links at their actual fields.
    const nameField=all.find(p=>p.kind==="literal" && (p.role==="label" || /preferred name|^name$|^label$|^title$/i.test(p.label)));
    const ordered=[...new Set([nameField,...all.filter(p=>p.target && p.target!==c.id),...all.filter(p=>p.target),...all].filter(Boolean))];
    for(const field of expanded.has(c.id)?ordered:ordered.slice(0,4)) {
      const row=el("div","graph-field"), name=el("div","graph-field-text");
      name.append(el("span","",field.label));
      const target=field.target && included.has(field.target)?term(field.target):null;
      const example=examples[field.id];
      if(target || example) {
        const value=el("small",target?"connected-value":"",target?"→ "+target.label:example);
        value.title=example || target.label;name.append(value);
      }
      name.title=field.label;
      row.append(name);
      if(field.kind!=="literal") {
        const port=button("","link-port",event=>{
          if (event.detail===0 && !state.readonly) {pending=field.id;pendingOrigin=c.id;status("Choose the destination card. Press Escape to cancel.");}
        });
        port.ariaLabel="Connect "+c.label+" · "+field.label;port.title=port.ariaLabel;port.disabled=!!state.readonly;
        port.onpointerdown=event=>startPort(event,field);
        sockets.set(c.id+"|"+field.id,port);row.append(port);
      }
      node.append(row);
    }
    if(all.length>4) node.append(button(expanded.has(c.id)?"Show fewer fields":"Show all "+all.length+" fields","more-fields",()=>{
      if(expanded.has(c.id)) expanded.delete(c.id);else expanded.add(c.id);render();
    }));
    return node;
  }
  function sizePaper() {
    let w=320,h=280;
    for(const [id,n] of nodes) {w=Math.max(w,positions[id].x+n.offsetWidth+40);h=Math.max(h,positions[id].y+n.offsetHeight+45);}
    $("paper").style.width=w+"px";$("paper").style.height=h+"px";$("paper").style.transform="scale("+zoom+")";
    $("extent").style.width=Math.ceil(w*zoom)+"px";$("extent").style.height=Math.ceil(h*zoom)+"px";
    return {w,h};
  }
  function wire(x,y,a,b,focused,title,via) {
    const path=svg("path"), bend=Math.max(40,Math.abs(a-x)*0.45);
    if(via!==undefined && a<x+24) {
      path.setAttribute("d",`M ${x} ${y} h 18 V ${via} H ${a-18} V ${b} H ${a}`);
    } else path.setAttribute("d",`M ${x} ${y} C ${x+bend} ${y}, ${a-bend} ${b}, ${a} ${b}`);
    path.setAttribute("class",focused?"graph-wire focus":"graph-wire");
    if(title){ const hint=svg("title");hint.textContent=title;path.append(hint);}
    $("wires").append(path);
  }
  function drawWires(pointer) {
    const layer=$("wires");layer.replaceChildren();const bounds=$("paper").getBoundingClientRect();
    for(const [id,n] of nodes){
      for(const p of fieldsFor(id)) {
        if(!nodes.has(p.target) && !(p.id===pending && pointer)) continue;
        const port=sockets.get(id+"|"+p.id), rect=(port || n.querySelector("header")).getBoundingClientRect();
        const x=((port?rect.left+rect.width/2:rect.right)-bounds.left)/zoom;
        const y=(rect.top+rect.height/2-bounds.top)/zoom;
        if(nodes.has(p.target)) {
          const to=positions[p.target];wire(x,y,to.x,to.y+20,id===selected||p.target===selected,p.label,Math.min(positions[id].y,to.y)-12);
        }
        if(p.id===pending && id===pendingOrigin && pointer) wire(x,y,pointer.x,pointer.y,true);
      }
    }
  }
  function render() {
    $("cards").replaceChildren();nodes=new Map();sockets=new Map();
    const ordered=[];
    const visit=id=>{
      if(ordered.includes(id) || !included.has(id)) return;
      ordered.push(id);
      for(const p of fieldsFor(id)) if(p.target) visit(p.target);
    };
    for(const id of included) visit(id);
    ordered.forEach((id,i)=>{const node=card(term(id),i);nodes.set(id,node);$("cards").append(node);});
    $("card-count").textContent=included.size+" "+(included.size===1?"card":"cards");
    $("viewport").classList.toggle("empty",!included.size);
    renderTray();renderFieldTray();sizePaper();drawWires();
  }
  document.addEventListener("pointermove",event=>{
    if(!gesture) return;
    if(gesture.type==="link"){drawWires(point(event));return;}
    const {id,startX,startY,x,y}=gesture; const pos=positions[id];
    pos.x=Math.max(0,x+(event.clientX-startX)/zoom);pos.y=Math.max(0,y+(event.clientY-startY)/zoom);
    nodes.get(id).style.left=pos.x+"px";nodes.get(id).style.top=pos.y+"px";sizePaper();drawWires();
  });
  document.addEventListener("pointerup",event=>{
    if(!gesture) return;
    const hit=document.elementFromPoint(event.clientX,event.clientY);
    const g=gesture;gesture=null;
    if(g.type==="move"){
      if(hit?.closest("#card-tray")) exclude(g.id);else remember();
    }else if(Math.hypot(event.clientX-g.startX,event.clientY-g.startY)>5){
      const target=hit?.closest("[data-card]");
      if(target) connect(target.dataset.card);else {pending=null;status("");drawWires();}
    }
  });
  document.addEventListener("pointercancel",()=>{gesture=null;pending=null;drawWires();});
  document.addEventListener("keydown",e=>{if(e.key==="Escape"){gesture=null;pending=null;status("");drawWires();}});
  $("viewport").ondragover=e=>{if(e.dataTransfer.types.includes("text/x-lodeon-card")) e.preventDefault();};
  $("viewport").ondrop=e=>{const id=e.dataTransfer.getData("text/x-lodeon-card");if(id){e.preventDefault();place(id,point(e));}};
  $("card-filter").oninput=renderTray;
  $("field-filter").oninput=renderFieldTray;
  $("ontology-cards").onclick=async()=>{
    setBusy(true);
    try {
      const data=await request("ontology");
      const human=t=> t.label && t.label!==t.iri ? t.label : t.iri.split(/[#/:]/).filter(Boolean).pop() || t.iri;
      vocabulary.classes=data.classes.map(t=>({...t,label:human(t)}));
      vocabulary.properties=data.properties.map(t=>({label:human(t),kind:t.kind,path:t.iri}));
      render();status("Vocabulary loaded. Drag cards or fields from the tray.");
    }catch(e){status(e.message,true);}finally{setBusy(false);}
  };
  $("graph-address").oninput=()=>{
    if(!state.key && stagedEndpoint && stagedEndpoint!==$("graph-address").value) {
      dirty=false;stagedEndpoint=null;$("workbench").hidden=true;$("address-only").hidden=true;status("");
    }
  };
  function scale(value) {zoom=Math.max(.25,Math.min(1.6,value));sizePaper();drawWires();}
  $("zoom-in").onclick=()=>scale(zoom+.15);$("zoom-out").onclick=()=>scale(zoom-.15);
  $("zoom-fit").onclick=()=>{const {w,h}=sizePaper();scale(Math.min(1,$("viewport").clientWidth/w,$("viewport").clientHeight/h));$("viewport").scrollTo(0,0);};
  $("connect-graph").onsubmit=e=>{e.preventDefault();build();};$("build-canvas").onclick=build;
  $("save-canvas").onclick=async()=>{setBusy(true);try{await persist();status("Graph saved.");}catch(e){status(e.message,true);}finally{setBusy(false);}};
  $("address-only").onclick=async()=>{setBusy(true);try{const data=await request("address",{endpoint:$("graph-address").value,method});location.assign("/graphs/design/"+encodeURIComponent(data.existing || data.key));}catch(e){status(e.message,true);}finally{setBusy(false);}};
  window.addEventListener("beforeunload",event=>{if(dirty){event.preventDefault();event.returnValue="";}});
  if(profile){install(profile,{},true);
    let requested=false;
    try {
      requested=sessionStorage.getItem("lodeon-open-sampled-graph")===state.storage+":"+state.key;
      sessionStorage.removeItem("lodeon-open-sampled-graph");
    } catch {}
    if(requested && !profile.classes.length && !state.readonly){build();return;}
if(state.readonly)status(state.readonly);else if(!profile.classes.length)status("This connection is saved. Build a canvas to explore a sample.");}
})();
