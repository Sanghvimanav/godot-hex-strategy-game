'use strict';
const $ = s => document.querySelector(s);
const main = $('main');
const title = s => s ? s[0].toUpperCase() + s.slice(1).replaceAll('_',' ') : '—';
const pct = x => x == null ? '—' : (100*x).toFixed(1)+'%';
const delta = x => x == null ? '—' : `<b class="${x<0?'Loss':'Win'}">${x>0?'+':''}${x.toFixed(1)} pp</b>`;
const interval = s => s.elo_interval95 ? s.elo_interval95.map(Math.round).join(' to ') : '—';
const outcome = s => `${s.wins} / ${s.draws} / ${s.losses}`;
const versus = r => title(r.candidate)+' vs '+title(r.opponent);
const link = (r,g='',turn=1,label='Replay') => `<a href="#arena/${r}/${g}/${turn}">${label}</a>`;
const metric = (name,value) => `<div>${name}<b>${value}</b></div>`;
const panel = (name,body) => `<article><h2>${name}</h2>${body}</article>`;
const note = text => `<p>${text}</p>`;
const empty = note('No verified games available.');
const table = (headers,rows) => rows.length ? `<div class="scroll" tabindex="0"><table>
  <thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead>
  <tbody>${rows.map(row=>`<tr>${row.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>` : empty;
const options = (items,selected) => items.map(([id,label]) =>
  `<option value="${id}" ${id===selected?'selected':''}>${label}</option>`).join('');
let data, rows, done, boards, weak, version=0;

function operations(){
  const o=data.operations;
  if(!o) return '';
  const list=values=>Array.isArray(values)?values.join(', ')||'None':title(values);
  const last=o.last_verified_run, report=o.supervised, inventory=o.recovery, meter=o.weekly_meter;
  const scope=meter.exception;
  const summary=typeof report==='string'?title(report):
    `${report.verified} of ${report.expected} games verified · ${report.pending_games} pending<br>`+
    `${report.settled_arms} of ${report.arms} arms settled successfully · ${report.complete?'Complete':'Partial'}<br>`+
    `Acceptance · ${report.accepted===null?'Pending':report.accepted?'Passed':'Blocked'}`;
  const counts=typeof inventory==='string'?title(inventory):
    Object.entries(inventory).map(([k,v])=>v+' '+k).join(' · ');
  return panel('Research status',note(`As of ${new Date(o.as_of).toLocaleString()} · Integration <code>${o.integration_revision}</code>`)+
    note(`Pending games · <strong>${o.pending_games}</strong>`)+
    table(['Controller','Campaign','Check-ins','Power'],
      [[title(o.controller),title(o.campaign),title(o.check_ins),o.power]])+
    note(`Admission blockers · ${list(o.admission_blockers)}. <a href="#resources">Inspect resource limits →</a>`))+
    '<div class="split">'+panel('Evidence',table(['Source','Latest snapshot'],[
      ['Champion',title(o.champion)],['Last verified run',last.id?last.id+' · '+last.at:title(last)],
      ['Supervised report',summary],['Recovery inventory',counts]]))+
    panel('Operator context',note(title(o.operator_context)+(o.observed_at?' · '+o.observed_at:''))+
      table(['Review','Scope'],[['Retained Challengers',list(o.retained_challengers)],
        ['Unanswered questions',list(o.unanswered_questions)],['Approval',title(o.approval_scope)],
        ['Weekly meter',title(meter.status)],['Meter exception',scope?scope.attempt_id+' until '+scope.expires_at:'None recorded']])+
      note('This view cannot authorize work.'))+'</div>';
}

function overview(){
  if(!data.archive && data.mode==='unavailable') return operations()+note('Controller unavailable. Check the private root and journal.');
  const games = done.flatMap(r=>r.games);
  const pending = rows.filter(r=>['planned','in_progress'].includes(r.status));
  const overall = weak?.overall;
  const labels = data.arms?.map(id=>title(done.find(r=>r.id===id)?.candidate));
  const head = `<section>${metric('Completed experiments',done.length)}${metric('Verified games',games.length)}
    ${metric('Pending experiments',data.archive?'—':pending.length)}
    ${metric('New losses',overall?weak.new_losses.length:'—')}</section>`;
  const coverage = boards.map(([pool,board])=>{
    const leader = board?.leaderboard[0];
    return panel(title(pool)+' league', board ?
      note(leader?.research_score!=null ? `Highest score · ${variant(board,leader.id)} (${pct(leader.research_score)})` :
        'No weighted leader. Complete coverage is required.')+
      note(`Strongest research slot · ${title(board?.reference)} (provisional)`)+
      '<a href="#league">Inspect opponents →</a>' : note('League unavailable.'));
  }).join('');
  const comparisons = overall ? panel('Match scores by opponent',
    `<p><i></i> ${labels?.[0]||"Control"}　<i class="trial"></i> Trial · ${labels?.[1]||"—"}　<span>Δ in pp</span></p>`+
    Object.entries({...weak.opponent,overall}).map(([name,s])=>
      `<div class="comparison"><strong>${title(name)}</strong><div>${[s.control,s.trial].map((arm,i)=>
      `<div class="track"><progress aria-label="${name} ${i?'trial':'control'}" class="${i?'trial':''}" value="${arm.score??0}" max="1"></progress>${pct(arm.score)}</div>`).join('')}</div>${delta(s.delta_pp)}</div>`).join('')+
    note(`Resolved games only. Counting caps as losses gives ${pct(overall.control.caps_as_losses)} for control and ${pct(overall.trial.caps_as_losses)} for trial.`)) :
    panel('Experiment activity',work(rows.slice(-6)));
  return operations()+head+`<div class="split"><div>${comparisons}</div><div>`+coverage+
    panel('Loss review',overall ?
      note(weak.ranking.length ? `${title(weak.ranking[0].hypothesis)} leads with ${weak.ranking[0].frequency} affected matchups.` : 'No ranked hypotheses.')+
      '<a href="#weaknesses">Review regressions →</a>' : weaknessEmpty())+
    creators()+
    '</div></div>'+historyTable(done);
}

function work(items){
  return table(['Experiment','Pool','Status','Verified games','Limit'],items.map(r=>[
    r.games?.length ? link(r.id,'',1,r.id) : r.id,title(r.pool),title(r.status),r.games?.length??'—',r.limit??'—']));
}

function historyTable(items){
  return panel('Results over time',note('In measurement order. Opponents and work limits may differ. Elo ranges reflect uncertainty across openings.')+
    table(['Measured · UTC','Pool','Challenger vs opponent','Score','W / D / L','Caps','Caps as losses','Elo Δ','95% range'],
      items.map(r=>[new Date(r.at).toISOString().slice(5,19).replace('T',' '),title(r.pool),link(r.id,'',1,versus(r)),
      pct(r.stats.match_score),outcome(r.stats),r.stats.unresolved,pct(r.stats.caps_as_losses),
      r.stats.elo_difference==null?'—':Math.round(r.stats.elo_difference),interval(r.stats)])));
}

function creators(){
  const series=(data.learning?.runs??[]).filter(r=>r.creator);
  return panel('Creator series',series.length ?
    table(['Generation','Checkpoint','AI wins / all games'],series.map(r=>[
      r.generation,r.checkpoint.slice(0,12),r.creator.ai_wins+' / '+r.creator.total_games]))+
    note('Outright wins only. Draws and unresolved games count toward the total.') :
    note('No creator results recorded. Bot comparisons cannot establish human parity.'));
}

function learning(){
  const runs=data.learning?.runs;
  if(!runs?.length) return '';
  const best=data.learning.best_validated;
  const digest=value=>value?`<details><summary>${value.slice(0,12)}</summary><code>${value}</code></details>`:'—';
  return panel('Training generations',note('Highest validated Sentinel score among active checkpoints · '+
    (best?`<code>${best}</code>`:'Unknown'))+
    table(['Generation','Experiment','Phase','Status','Games','Worker seconds','USD','Usable rows','Rows / hour'],
      runs.map(r=>[r.generation,r.id,title(r.phase),title(r.status),r.games,r.seconds,r.incremental_usd,r.rows??'—',
        r.rows!=null && r.seconds?Math.round(r.rows*3600/r.seconds):'—']))+
    note('Settled usage includes interruptions. Open reservations appear in <a href="#resources">Resources</a>.'))+
    panel('Bot comparisons',table(['Generation','Checkpoint','Integrity','Retention','vs Sentinel','Gain / hour','Replay SHA-256'],
      runs.map(r=>[r.generation,digest(r.checkpoint),r.verified?'Verified':'Unverified',title(r.retention),
        pct(r.score),delta(r.gain_pp_per_hour),digest(r.replay_sha256)]))+
      note('Gain compares matched control scores in percentage points per worker-hour. A dash means unknown.'))+
    creators();
}

function compareVersions(left,right){
  const runs=data.learning?.runs??[];
  if(!runs.length) return '';
  const a=runs.find(r=>r.id===left)??runs[0];
  const b=runs.find(r=>r.id===right && r!==a)??runs.find(r=>r!==a);
  const select=(id,label,current)=>`<label>${label}<select id="${id}">${options(
    runs.map(r=>[r.id,[r.report?.question_id,r.report?.config.family,r.id].filter(Boolean).join(' · ')]),current.id)}</select></label>`;
  const pair=b?[a,b]:[a];
  const reports=pair.map(r=>r.report??{});
  const configs=reports.map(r=>r.config??{});
  const controls=['phase','dataset','split','sources_sha256','fixture','seeds_sha256','objective','search','evaluator_sha256',
    'budget_ms','code_revision','rules_version','hardware','runtime'];
  const model=['family','design_parent','weight_parent','parameters','features','history','optimizer','schedule'];
  const different=values=>values.length===2 && JSON.stringify(values[0])!==JSON.stringify(values[1]);
  const changed=controls.filter(k=>different(configs.map(c=>c[k])) && configs.every(c=>c[k]!=null));
  const absent=controls.filter(k=>configs.some(c=>c[k]==null));
  const labels=keys=>keys.map(title).join(', ');
  const missing='<span>Missing</span>';
  const display=v=>v==null?missing:Array.isArray(v)?v.join(', ')||'None':v;
  const row=(name,values)=>[different(values)?`<b class="difference">${name}</b>`:name,...values.map(display)];
  const grid=lines=>`<div class="versions">${table(['Field',...pair.map(r=>r.id)],lines)}</div>`;
  const reference=r=>`<a href="#experiments/${r.id}">${r.report?.question_id??'Unknown question'} · ${r.id}</a>`;
  const details=pair.map(r=>`<div><h3>${reference(r)}</h3>`+
    (r.report?note(`records/${r.id}.json · v${r.report.schema} · ${title(r.report.record_status)}`)+
      note(r.report.hypothesis)+note(r.report.change)+note(r.report.interpretation)+
      note(`<b>Next decision</b> · ${r.report.next_decision}`)+
      (r.report.history.length?r.report.history.map(h=>note(`<b>${h.date} · ${h.status}</b><br>${h.reason}<br>Next · ${h.next_action}`)).join(''):
        note('Missing question history.')):note('Missing verified comparison report.'))+'</div>').join('');
  const measured=['tactics','latency_ms'].flatMap(k=>{
    const fields=new Set(reports.flatMap(r=>Object.keys(r[k]??{})));
    return fields.size?[...fields].sort().map(f=>row(title(k)+' · '+title(f),reports.map(r=>r[k]?.[f]))):
      [row(title(k),reports.map(()=>null))];
  });
  const epochs=new Set(reports.flatMap(r=>r.curve?.map(p=>p.epoch)??[]));
  const losses=[...epochs].sort((x,y)=>x-y).map(epoch=>row('Loss · epoch '+epoch,
    reports.map(r=>r.curve?.find(p=>p.epoch===epoch)?.loss)));
  return panel('Compare versions',
    (b?`<div class="filters">${select('left','Reference',a)}${select('right','Comparison',b)}</div>`:
      note('Add a second Experiment to compare versions.'))+
    (left && (left!==a.id || (right && right!==b?.id))?note('Requested pair unavailable. Showing the available selection.'):'')+
    (changed.length?note('<b class="Loss">Incomparable controls</b> · '+labels(changed)):'')+
    (absent.length?note('Missing controls · '+labels(absent)):'')+
    note('Highlighted fields differ. Check controls and evidence quality before attributing a change.')+
    grid([row('Checkpoint SHA-256',pair.map(r=>r.checkpoint)),
      row('Integrity',pair.map(r=>r.verified?'Verified':'Unverified')),
      ...[...model,...controls].map(k=>row(title(k),configs.map(c=>c[k]))),
      row('Training rows',pair.map(r=>r.rows)),row('Distinct rows',reports.map(r=>r.distinct_rows))]))+
    panel('Bot evidence and cost',grid([
      row('Evidence quality',reports.map(r=>r.quality && title(r.quality))),
      row('Sentinel score',pair.map(r=>r.score==null?null:pct(r.score))),
      row('Score interval',reports.map(r=>r.interval?.map(pct).join(' – '))),
      ...measured,...(losses.length?losses:[row('Learning curve',reports.map(()=>null))]),
      row('Games / limit',pair.map(r=>r.games+' / '+r.limits.games)),
      row('Worker seconds / limit',pair.map(r=>r.seconds+' / '+r.limits.compute_seconds)),
      row('Incremental USD',pair.map(r=>r.incremental_usd)),
      row('Attempts',pair.map(r=>r.attempts)),
      row('Resumed from',pair.map(r=>r.resumed_from.join(', ')||'No resume')),
      row('Private replay SHA-256',pair.map(r=>r.replay_sha256))]))+
    panel('Question history and decisions',`<div class="split">${details}</div>`+
      note('Browse records · '+runs.map(reference).join(' · ')));
}

main.addEventListener('change',event=>{
  if(['left','right'].includes(event.target.id)){
    const a=$('#left').value, b=$('#right').value;
    if(a===b) (event.target.id==='left'?$('#right'):$('#left')).value=
      data.learning.runs.find(r=>r.id!==a).id;
    location.hash='experiments/'+$('#left').value+'/'+$('#right').value;
  }
});

function experiments(left,right){
  return compareVersions(left,right)+learning()+panel('Experiment register',work(rows))+historyTable(done);
}

function variant(board,id){
  const r=done.find(r=>board.experiments[r.id]?.candidate===id);
  return title(r?.candidate)+' · '+id.slice(0,6);
}

function league(){
  return boards.map(([pool,board])=>`<h2>${title(pool)}</h2>`+standings(board)).join('');
}

function standings(board){
  if(!board) return note('League unavailable. Check that completed reports match the roster revision and opponents.');
  if(!board.leaderboard.length) return empty;
  return note('Weighted research scores require resolved results in every opponent, faction and map cell. Champion qualification remains unassessed.')+
    board.leaderboard.map(r=>panel(variant(board,r.id),note(`Weighted score ${pct(r.research_score)} · Elo 95% range ${interval(r)} · ${r.missing_cells.length} missing cells · ${r.unresolved_cells.length} unresolved cells`)+
      table(['Opponent','Games','Score','W / D / L','Caps','Terran','Zerg','Elo 95% range'],Object.entries(r.opponents).map(([name,s])=>[
        title(name),s.games,pct(s.match_score),outcome(s),s.unresolved,pct(s.factions.terran.match_score),pct(s.factions.zerg.match_score),interval(s)]))+
      Object.entries(r.opponents).filter(([,s])=>s.games).map(([name,s])=>`<details><summary>${title(name)} by map</summary>`+
        table(['Map','Score','Caps as losses','Games'],Object.entries(s.families).map(([family,m])=>[title(family),pct(m.match_score),pct(m.caps_as_losses),m.games]))+'</details>').join(''))).join('')+
    board.comparisons.map(c=>panel(variant(board,c.right)+' minus '+variant(board,c.left),
      note(`${c.equal_work_limits?'Equal':'Unequal'} work limits · ${c.openings} matched openings · ${c.unmatched_pairs} unmatched pairs`)+
      table(['Opponent','Matched change','Caps as losses','Unmatched resolved seats'],Object.entries(c.opponents).map(([k,v])=>
      [title(k),delta(v.match_score_delta==null?null:v.match_score_delta*100),delta(v.caps_as_losses_delta*100),v.unmatched_resolved_seats])))).join('');
}

function weaknessEmpty(){
  return note(weak==='unavailable'?'Matched evidence unavailable. Check pair identities, artifacts and opening compatibility.':
    'No weakness report. Select matched control and trial Experiments with --pair.');
}

function weaknesses(){
  if(!weak?.overall) return weaknessEmpty();
  const split = key => panel(title(key)+' results',table([title(key),'Control','Trial','Change','Review'],
    Object.entries(weak[key]).map(([k,v])=>[title(k),pct(v.control.score),pct(v.trial.score),delta(v.delta_pp),v.investigate?'Investigate':'—'])));
  return panel('Ranked hypotheses',note('A divergence is a review point. It does not prove a cause.')+
    (weak.ranking.length ? table(['Hypothesis','Frequency','Openings','Lost points','Opponents'],weak.ranking.map(r=>
      [title(r.hypothesis),r.frequency,r.distinct_openings,r.lost_points,r.opponents])):note('No ranked hypotheses.'))+
    note('Blocking findings · '+(weak.blocks.map(title).join(', ')||'None recorded')))+
    panel('New losses',weak.new_losses.length ? table(['Opponent','Map','Side','Termination','First difference','Replay'],
      weak.new_losses.map(r=>[title(r.opponent),title(r.family),title(r.faction),title(r.termination),'Turn '+r.first_difference.turn,
        link(...r.control,r.first_difference.turn,'Control')+' · '+link(...r.trial,r.first_difference.turn,'Trial')])):note('No new losses.'))+
    split('faction')+split('family')+panel('Decision latency',table(['Arm','Decisions','95th percentile','Budget misses'],
      Object.entries(weak.measures).map(([name,m])=>[title(name),m.decisions,m.p95_ms+' ms',m.target_misses])));
}

function resources(){
  const r=data.resources;
  if(!r) return note('Resource use and remaining limits unavailable. Select a valid private controller root for daily accounting.');
  const meter=data.operations.weekly_meter;
  return panel('Weekly meter',note(title(meter.status))+(meter.observed_at?
    table(['Used','Observed','Reset','Blocker'],[[meter.used,meter.observed_at,meter.reset_at,title(meter.blocker)]]):''))+
    panel('Daily limits · '+r.day+' Pacific',table(['Resource','Used','Reserved','Remaining'],
    [['games','Games'],['seconds','Compute seconds'],['incremental_usd','Incremental USD']].map(([k,name])=>[name,r[k].used,r[k].reserved,r[k].remaining]))+
    note('The ledger includes outstanding reservations. Remaining capacity does not authorize dispatch.'))+
    panel('Controller',note(`Mode · ${title(data.mode)}　 SQLite index · ${title(data.index)}`));
}

function battlefield(frame){
  if(!frame.units.length || !frame.radius) return note('No board snapshot recorded for this turn.');
  const point = ([q,r]) => [Math.sqrt(3)*(q+r/2),1.5*r];
  const hex = Array.from({length:6},(_,i)=>[Math.sin(i*Math.PI/3),Math.cos(i*Math.PI/3)]).join(' ');
  let cells='';
  const n=frame.radius;
  if(!Number.isInteger(n)||n<1||n>32) return note('Unsupported board dimensions.');
  for(let q=-n;q<=n;q++) for(let r=-n;r<=n;r++){
    if(Math.abs(q+r)>n) continue;
    const [x,y]=point([q,r]);
    const side=Object.keys(frame.commands).find(k=>String(frame.commands[k])===String([q,r]));
    cells+=`<polygon class="${side||''}" points="${hex}" transform="translate(${x} ${y})"/>`;
  }
  const markers=frame.units.map(u=>{
    const [x,y]=point(u.cell);
    return `<g class="${u.side}" transform="translate(${x} ${y})"><title>${title(u.name)} · ${u.hp} HP</title><circle r=".68"/><text y=".19">${u.id}</text></g>`;
  }).join('');
  const width=Math.sqrt(3)*(n+.65),height=1.5*n+1.2;
  return `<svg role="img" aria-label="Positions before orders" viewBox="${-width} ${-height} ${2*width} ${2*height}">${cells}${markers}</svg>`+
    note('Terran in blue · Zerg in red. Outlines mark command hexes.');
}

async function play(r,g,turn){
  const stamp=version;
  const player=$('#player');
  try{
    const response=await fetch(`replay/${r.id}/${g.id}`);
    if(!response.ok) throw Error();
    const frames=clean(await response.json());
    if(stamp!==version) return;
    function draw(i){
      const f=frames[i-1];
      $('#number').textContent='Turn '+i+' of '+frames.length;
      $('#turn').value=i;
      $('#prev').disabled=i===1;
      $('#next').disabled=i===frames.length;
      $('#board').innerHTML=battlefield(f);
      $('#orders').innerHTML=table(['Unit','Order','Target'],f.orders.map(a=>{
        const unit=f.units.find(u=>u.side===a.side&&u.id===a.id);
        return [`<b class="${a.side}">${title(a.side)} ${a.id}</b><br>${title(unit?.name)}`,title(a.action),a.target.join(', ')];
      }));
    }
    player.innerHTML=`<div class="bar"><button id="prev">Previous</button><b id="number" aria-live="polite"></b><button id="next">Next</button></div>
      <input id="turn" type="range" aria-label="Turn" min="1" max="${frames.length}">
      <div class="split"><div id="board"></div><div id="orders"></div></div>`;
    $('#turn').oninput=e=>draw(Number(e.target.value));
    $('#prev').onclick=()=>draw(Number($('#turn').value)-1);
    $('#next').onclick=()=>draw(Number($('#turn').value)+1);
    draw(Math.max(1,Math.min(frames.length,Number.parseInt(turn)||1)));
  }catch{
    player.textContent='Replay unavailable. Check the local evidence and refresh.';
  }
}

function arena(exp,id,turn){
  const active=rows.filter(r=>r.status==='in_progress');
  const list=[...active,...rows.filter(r=>r.status==='invalidated'),...done].filter(r=>r.games?.length);
  const status=data.archive?'Archived validation games. Live controller unavailable.':
    `Controller ${data.mode} · ${active.length} in progress. Refresh to check for new receipts.`;
  if(!list.length) return note(status)+work(rows);
  const r=list.find(r=>r.id===exp)||list[0];
  const g=r.games.find(g=>g.id===id)||r.games[0];
  if((exp&&exp!==r.id)||(id&&id!==g.id)) return note('Selected replay unavailable.')+'<a href="#arena">Browse available games</a>';
  setTimeout(()=>{
    if(!$('#player')) return;
    $('#experiment').onchange=e=>location.hash='arena/'+e.target.value;
    $('#game').onchange=e=>location.hash='arena/'+r.id+'/'+e.target.value;
    play(r,g,turn);
  },0);
  return note(status)+`<div class="filters"><label>Experiment<select id="experiment">${options(list.map((a,i)=>[a.id,(i+1)+'. '+title(a.pool)+' · '+versus(a)]),r.id)}</select></label>
    <label>Game<select id="game">${options(r.games.map((a,i)=>[a.id,`${i+1}. ${title(a.family)} · ${title(a.side)} · ${title(a.result)}`]),g.id)}</select></label></div>`+
    panel(`${title(g.result)} · ${title(g.reason)}`,note(r.id+' · '+g.id)+ '<div id="player">Loading replay…</div>');
}

function render(){
  if(!data) return;
  version++;
  const [view,...args]=location.hash.slice(1).split('/');
  const views={overview,arena,experiments,league,weaknesses,resources};
  const page=Object.hasOwn(views,view)?view:'overview';
  const nav=$('nav a[href="#'+page+'"]');
  document.querySelectorAll('nav a').forEach(a=>a.removeAttribute('aria-current'));
  nav.setAttribute('aria-current','page');
  const unavailable=rows.filter(r=>r.status==='unavailable').length;
  main.innerHTML=`<h1>${nav.textContent}</h1>`+
    (unavailable?note(`${unavailable} unavailable. Check missing or invalid artifacts in Experiments.`):'')+views[page](...args);
}

function clean(value){
  if(typeof value==='string') return value.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
  if(Array.isArray(value)) return value.map(clean);
  if(value && typeof value==='object') return Object.fromEntries(Object.entries(value).map(([k,v])=>[clean(k),clean(v)]));
  return value;
}

async function refresh(){
  $('#refresh').disabled=true;
  $('#source').textContent='Checking local evidence…';
  try{
    const response=await fetch('summary.json');
    if(!response.ok) throw Error();
    data=clean(await response.json());
    rows=data.experiments;
    done=rows.filter(r=>r.status==='completed').sort((a,b)=>Date.parse(a.at)-Date.parse(b.at));
    boards=Object.entries(data.leagues ?? {[data.pool]:data.league});
    weak=data.weaknesses;
    const state=data.archive?'Validation archive':`Controller ${data.mode} · Index ${data.index}`;
    $('#source').textContent=`${state}　/　Read only　/　Checked ${new Date().toLocaleTimeString()}`;
    render();
  }catch{
    $('#source').textContent=data?'Stale view. Refresh failed.':'Evidence unavailable. Check the local server.';
  }finally{ $('#refresh').disabled=false; }
}
window.onhashchange=()=>{ render(); window.scrollTo(0,0); };
$('#refresh').onclick=refresh;
refresh();
