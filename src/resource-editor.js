// Standalone resource links enter the same tab-owned graph draft as sidebar navigation.
if (document.getElementById("resource-screen") && !document.getElementById("graph-canvas")) {
  const url=new URL(location.href);
  location.replace(url.pathname.replace("/resources/","/design/")+"#resource/"+encodeURIComponent(url.search.slice(1)));
}

function bindGraphResource(screen, {stage, request, working, preview, draft}) {
  const form=screen.querySelector("#resource-form");
  const text=screen.querySelector("#resource-text");
  const kind=screen.dataset.kind, create=screen.dataset.create==="1";
  const box=screen.querySelector("[data-scenario]");
  const data=box && JSON.parse(box.dataset.scenario);
  const entries={conditions:[],actions:[]};
  const name=screen.querySelector('[name="label"]');
  const el=(tag,label)=>Object.assign(document.createElement(tag),{textContent:label});
  const selectOption=(select,value,label)=>select.add(new Option(label,value));
  const input=(value)=>Object.assign(document.createElement("input"),{value});
  if (draft && form) {
    text.value=draft.content;
    if(name) name.value=draft.label;
  }
  if(form && screen.querySelector("[data-chains]")){
    const chains=JSON.parse(screen.querySelector("[data-chains]").dataset.chains);
    const {chain,position,role,when}=form.elements;
    const effect=()=>{
      screen.querySelector("[data-workflow-name]").textContent=chain.selectedOptions[0].text;
      screen.querySelector("[data-workflow-use]").textContent=chain.value ? role.selectedOptions[0].text+" message · "+when.selectedOptions[0].text : "";
      screen.querySelector("[data-placement]").textContent=(chain.value ? position.selectedOptions[0]?.text : "Choose a workflow")+" →";
      screen.querySelector("[data-effect]").textContent=chain.value
        ? "The model receives this "+role.value+" message during "+chain.selectedOptions[0].text.toLowerCase()+
          (when.value ? " when "+when.value+" applies." : " on every use of this workflow.")
        : "The instruction is available for a follow-up rule or a future workflow.";
    };
    const update=()=>{
      position.replaceChildren(new Option("First instruction","0"));
      (chains[chain.value] || []).forEach((step,i)=>selectOption(position,String(i+1),"After "+step.prompt));
      position.value=String((chains[chain.value] || []).length);effect();
    };
    chain.onchange=update;position.onchange=role.onchange=when.onchange=effect;
    if(draft?.workflow) {
      chain.value=draft.workflow.chain;role.value=draft.workflow.role;when.value=draft.workflow.when;
    }
    else if("finalSynthesis" in chains)chain.value="finalSynthesis";
    update();if(draft?.workflow){position.value=String(draft.workflow.position);effect();}
  }
  // The Core parser provides the original line of each condition and action.
  // Edit that line only. Tables, comments and other scenarios stay in the file.
  function ruleLine(line, key) {
    const statuses={"story proposals are disabled":["Story proposals","Disabled"],"story proposals are enabled":["Story proposals","Enabled"],
      "current tool calls do not exist":["Pending tool calls","None"],"current tool calls exist":["Pending tool calls","Present"]};
    if(statuses[line])return [...statuses[line],v=>Object.keys(statuses).find(k=>statuses[k][0]===statuses[line][0] && statuses[k][1].toLowerCase()===v.toLowerCase()) || v];
    const m=line.match(/^the (last tool call|last tool status|follow-up phase|model task) is "([^"]+)"$/);
    if(m) return [{ "last tool call":"Last tool","last tool status":"Last tool status","follow-up phase":"Phase","model task":"Model task"}[m[1]],m[2],v=>'the '+m[1]+' is "'+v+'"'];
    const pattern=line.match(/^the user message (matches|does not match) "(.+)"$/);
    if(pattern) return [pattern[1]==="matches" ? "Question matches" : "Question excludes",pattern[2],v=>'the user message '+pattern[1]+' "'+v+'"'];
    const count=line.match(/^the last tool result has (\d+) rows$/);
    if(count) return ["Result rows",count[1],v=>"the last tool result has "+v+" rows"];
    const prompt=line.match(/^(continue model loop with prompt|retry model with prompt) "([^"]+)"$/);
    if(prompt) return [prompt[1].startsWith("continue") ? "Continue with instruction" : "Retry with instruction",prompt[2],v=>prompt[1]+' "'+v+'"'];
    return [key==="conditions" ? "Condition" : "Action",line,v=>v];
  }
  function makeRow(key,step) {
    const [caption,value,format]=ruleLine(step.text,key), row=el("div","");row.className="kg-rule-row";
    const instruction=key==="actions" && caption.endsWith("instruction");
    const label=el("label",instruction ? "Instruction selected by this rule" : caption);
    if(instruction){
      row.classList.add("kg-instruction-action");
      row.append(el("h3",caption.startsWith("Continue") ? "Continue the research turn" : "Retry the model call"));
    }
    row.append(label);
    let control;
    if(form){
      if(caption==="Story proposals" || caption==="Pending tool calls"){
        control=document.createElement("select");for(const option of caption==="Story proposals" ? ["Enabled","Disabled"] : ["None","Present"])selectOption(control,option,option);
        control.value=value;
      }else if(caption.endsWith("instruction")){
        control=document.createElement("select");for(const p of new Set([value,...data.prompts]))selectOption(control,p,p);
      }else control=input(value);
      control.setAttribute("aria-label",caption);row.append(control);control.oninput=sync;
    }else row.append(el("strong",value));
    if(key==="actions" && caption.endsWith("instruction")){
      const a=el("a","Read or edit this instruction →");a.className="kg-link";
      a.href="?kind=prompts&id="+encodeURIComponent(value)+"&fromRule="+encodeURIComponent(screen.dataset.id)+"&scenario="+data.scenario;row.append(a);
      if(control)control.onchange=()=>{a.href="?kind=prompts&id="+encodeURIComponent(control.value);sync();};
    }
    box.querySelector("[data-rule-"+key+"]").append(row);
    entries[key].push({line:step.line,read:()=>control ? format(control.value) : step.text});
  }
  let original=text?.value || "";
  function sync() {
    if(!box || !form) return;
    const lines=original.split("\n");
    if(create){
      const title=name.value.trim();
      text.value=["Feature: "+title,"","  Scenario: "+title,
        ...entries.conditions.map((s,i)=>"    "+(i ? "And " : "Given ")+s.read()),
        "    When follow-ups are evaluated",...entries.actions.map((s,i)=>"    "+(i ? "And " : "Then ")+s.read())].join("\n")+"\n";
      return;
    }
    // Add new lines at their original boundary, working backwards to retain offsets.
    const insert=[];
    for(const key of ["conditions","actions"]){
      const old=entries[key].filter(x=>x.line);
      for(const step of old){
        const i=step.line-1;
        lines[i]=lines[i].replace(/^(\s*(?:Given|And|Then)\s+).*/,(_,prefix)=>prefix+step.read());
      }
      const more=entries[key].filter(x=>!x.line);
      if(more.length && old.length){
        let at=old.at(-1).line;
        while(at<lines.length && /^\s*\|/.test(lines[at]))at++;
        insert.push([at,more.map(step=>"    And "+step.read())]);
      }
    }
    for(const [at,newLines] of insert.sort((a,b)=>b[0]-a[0]))lines.splice(at,0,...newLines);
    text.value=lines.join("\n");
  }
  if(box) {
    const defaults={conditions:['the last tool status is "success"','the last tool result has 0 rows','the user message matches ".+"'],
      actions:data.prompts.length ? ['continue model loop with prompt "'+data.prompts[0]+'"','retry model with prompt "'+data.prompts[0]+'"'] : []};
    for(const key of ["conditions","actions"]){
      for(const step of data[key])makeRow(key,step);
      if (!form) continue;
      const holder=box.querySelector("[data-rule-"+key+"]").parentElement;
      const add=document.createElement("select");
      selectOption(add,"",key==="conditions" ? "+ Add condition" : "+ Add action");
      for(const line of defaults[key])selectOption(add,line,ruleLine(line,key)[0]);
      selectOption(add,"custom","Other supported "+(key==="conditions" ? "condition" : "action"));
      add.setAttribute("aria-label",add.options[0].text);
      add.onchange=()=>{if(add.value)makeRow(key,{text:add.value==="custom" ? "" : add.value});add.value="";sync();};
      holder.append(add);
    }
    if(form){
      const raw=el("details","");const summary=el("summary","Edit Gherkin source");summary.className="kg-link";raw.append(summary);
      const label=form.querySelector('label[for="resource-text"]');
      const sources=Array.from(screen.querySelectorAll("details")).find(d=>d.querySelector("summary")?.textContent==="Source and registration");
      if(sources)sources.append(raw);else box.after(raw);
      text.setAttribute("form","resource-form");raw.append(label,text);
      const feedback=el("p","");feedback.setAttribute("role","status");raw.append(feedback);
      text.oninput=()=>{box.inert=true;};
      text.onchange=async()=>{
        const value=text.value;
        try {
          const steps=await request("scenario-steps",{content:value,scenario:data.scenario});
          if(text.value!==value)return;
          original=value;
          for(const key of ["conditions","actions"]){
            entries[key]=[];box.querySelector("[data-rule-"+key+"]").replaceChildren();
            for(const step of steps[key])makeRow(key,step);
          }
          box.inert=false;feedback.textContent="";
        } catch(error) {feedback.textContent=error.message;raw.open=true;}
      };
      if(create) {name.oninput=sync;if(!draft)sync();}
    }
  }
  const previewButton=screen.querySelector("[data-preview-prompt]");
  if(previewButton)previewButton.onclick=()=>preview("Instruction sent to the model",text.value);
  const variable=screen.querySelector("[data-variable]");
  if(variable)variable.onchange=()=>{
    if(!variable.value)return;
    text.setRangeText("{{"+variable.value+"}}",text.selectionStart,text.selectionEnd,"end");
    text.dispatchEvent(new Event("input",{bubbles:true}));variable.value="";text.focus();
  };
  const trial=screen.querySelector("[data-wording], [data-trial]");
  if(trial){
    const q=trial.querySelector("textarea");q.value=working.wording || "";
    if(trial.hasAttribute("data-trial") && q.value){
      const heading=screen.querySelector("h1"), scenario=heading.textContent;
      heading.textContent=q.value;
      trial.prepend(el("h2",scenario));
      q.addEventListener("input",()=>{heading.textContent=q.value || scenario;});
    }
    trial.querySelector("button").onclick=async()=>{
      const output=trial.querySelector('[aria-live]');output.replaceChildren();
      try{
        const result=await request("wording-check",{kind,id:screen.dataset.id,scenario:data?.scenario ?? Number(trial.dataset.trial),wording:q.value,content:text?.value});
        for(const [label,resultText] of result.conditions){const row=el("p",""),chip=el("strong",resultText);chip.className="kg-tag";row.append(chip," "+label);output.append(row);}
        output.prepend(el("strong","What the question alone establishes"));
      }catch(e){output.textContent=e.message;}
    };
    if(trial.hasAttribute("data-trial") && q.value)trial.querySelector("button").click();
  }
  if(form){
    form.onsubmit=async e=>{
      e.preventDefault();
      let id=screen.dataset.id || name?.value.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"");
      if(create && id && !/^[a-z]/i.test(id))id="graph-"+id;
      const value={id,kind,create,revision:form.elements.revision.value,content:text.value,
        label:name?.value || screen.querySelector("h1").textContent};
      if(create && kind==="prompts" && form.elements.chain.value)value.workflow={chain:form.elements.chain.value,role:form.elements.role.value,
        when:form.elements.when.value,position:Number(form.elements.position.value)};
      await stage(value);
    };
  }
}
