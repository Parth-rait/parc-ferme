import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { runScreeningModel } from "./model-preview.mjs";
import type { ScreeningConfig } from "./model-preview.mjs";
import { calculateStoryProgress } from "./story-progress.mjs";
import "@fontsource/chakra-petch/400.css";
import "@fontsource/chakra-petch/500.css";
import "@fontsource/chakra-petch/600.css";
import "@fontsource/chakra-petch/700.css";
import "@fontsource/share-tech-mono/400.css";
import "./style.css";
import "./story-motion.css";
import "./readability.css";

type Ggv = { manifest: { provenance: { label: string; origin: string; caveat: string }; world_commit?: unknown }; context_hash: string; envelope: { speed_mps: number[]; lateral_max_mps2: (number | null)[]; straight_drive_ax_mps2: (number | null)[]; straight_brake_ax_mps2: (number | null)[] } };
const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const fmt = (n: number, decimals = 2) => n.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
let ggv: Ggv;
let renderer: THREE.WebGLRenderer;
let scene: THREE.Scene;
let camera: THREE.PerspectiveCamera;
let cameraPath: THREE.CatmullRomCurve3;
let targetPath: THREE.CatmullRomCurve3;
let car: THREE.Group | null = null;
let carParts: { object: THREE.Object3D; position: THREE.Vector3; quaternion: THREE.Quaternion; offset: THREE.Vector3; phase: number }[] = [];
let orbitRing: THREE.Mesh;
let warmLight: THREE.PointLight;
let trackCurve: THREE.CatmullRomCurve3;
let motionMarker: THREE.Mesh;
let dustField: THREE.Points;
let capabilityScene: THREE.Group;
let mobileCamera: boolean | null = null;
let raf = 0;
let toastTimer = 0;
let pointerX = 0;
let pointerY = 0;
let targetX = 0;
let targetY = 0;
let scrollProgress = 0;
let scrollTarget = 0;
let dragYaw = 0;
let dragPitch = 0;
let dragStartX = 0;
let dragStartY = 0;
let dragging = false;
let cameraZoom = 1;
let motionPaused = false;
let lastFrame = 0;
let lastSceneStage = "";
let workbenchLocked = false;
let workbenchCameraPosition = new THREE.Vector3();
let workbenchLookAt = new THREE.Vector3();
let workbenchCarRotation = 0;

function showToast(message: string) {
  const toast = $("toast"); toast.textContent = message; toast.classList.add("show");
  window.clearTimeout(toastTimer); toastTimer = window.setTimeout(() => toast.classList.remove("show"), 3800);
}
function setLoader(message: string) { $("loader-state").textContent = message; }

function createScene() {
  const canvas = $("world") as HTMLCanvasElement;
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.65));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  scene = new THREE.Scene(); scene.background = new THREE.Color(0x171512); scene.fog = new THREE.Fog(0x171512, 13, 38);
  camera = new THREE.PerspectiveCamera(34, 1, .1, 100); camera.position.set(7.2, 4.3, 12.2);
  // Each scroll chapter gets a deliberate camera beat: assembled vehicle,
  // capability data, exploded components, then a closing full-car portrait.
  cameraPath=new THREE.CatmullRomCurve3([new THREE.Vector3(7.2,4.4,12.2),new THREE.Vector3(8.4,3.6,8.5),new THREE.Vector3(7.5,4.1,9.8),new THREE.Vector3(-8.2,5.3,11),new THREE.Vector3(-.5,4.2,13.4)],false,"centripetal",.25);
  targetPath=new THREE.CatmullRomCurve3([new THREE.Vector3(0,.55,0),new THREE.Vector3(3.1,.75,-.8),new THREE.Vector3(0,.3,0),new THREE.Vector3(0,.55,0),new THREE.Vector3(0,.4,0)],false,"centripetal",.25);
  const ambient = new THREE.HemisphereLight(0xded2c0, 0x22170e, 2.1); scene.add(ambient);
  const key = new THREE.DirectionalLight(0xffd3a3, 4.2); key.position.set(-5, 8, 7); scene.add(key);
  const rim = new THREE.DirectionalLight(0xc2d3eb, 3.5); rim.position.set(3, 4, -8); scene.add(rim);
  warmLight = new THREE.PointLight(0xdf7540, 24, 16); warmLight.position.set(5, 2, 3); scene.add(warmLight);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(180, 180), new THREE.MeshStandardMaterial({ color: 0x181613, roughness: .92, metalness: .05 })); floor.rotation.x = -Math.PI / 2; floor.position.y = -0.2; scene.add(floor);
  const grid = new THREE.GridHelper(80, 80, 0x65503b, 0x352f27); grid.position.y = -.185; const gm = grid.material as THREE.Material; gm.transparent = true; gm.opacity = .28; scene.add(grid);
  // Sculptural warm ring-light gives the vehicle a physical showroom stage.
  orbitRing = new THREE.Mesh(new THREE.TorusGeometry(5.2, .012, 8, 180), new THREE.MeshBasicMaterial({ color: 0xc47b4b, transparent: true, opacity: .42 })); orbitRing.rotation.x = Math.PI / 2; orbitRing.position.set(0, -.13, -.3); scene.add(orbitRing);
  const plinth = new THREE.Mesh(new THREE.CylinderGeometry(3.1, 3.4, .2, 96), new THREE.MeshStandardMaterial({ color: 0x29231c, metalness: .7, roughness: .43 })); plinth.position.set(0, -.09, 0); scene.add(plinth);
  const rimLine = new THREE.Mesh(new THREE.TorusGeometry(3.34, .017, 8, 128), new THREE.MeshBasicMaterial({ color: 0xdf9560, transparent: true, opacity: .85 })); rimLine.rotation.x = Math.PI / 2; rimLine.position.y = .018; scene.add(rimLine);
  trackCurve = new THREE.CatmullRomCurve3([new THREE.Vector3(-9,.04,-3),new THREE.Vector3(-7,.04,1),new THREE.Vector3(-4,.04,3),new THREE.Vector3(-1,.04,2),new THREE.Vector3(2,.04,4),new THREE.Vector3(6,.04,2),new THREE.Vector3(8,.04,-1),new THREE.Vector3(5,.04,-4),new THREE.Vector3(1,.04,-3),new THREE.Vector3(-4,.04,-5)],true,"catmullrom",.2);
  const line = new THREE.Mesh(new THREE.TubeGeometry(trackCurve, 240, .018, 5, true), new THREE.MeshBasicMaterial({ color: 0xc17b4b, transparent: true, opacity: .48 })); scene.add(line);
  const dotGeo = new THREE.BufferGeometry(); const dots = new Float32Array(720); for (let i=0;i<240;i++){const p=trackCurve.getPointAt(i/240); dots[i*3]=p.x;dots[i*3+1]=p.y+.02;dots[i*3+2]=p.z;} dotGeo.setAttribute("position",new THREE.BufferAttribute(dots,3)); scene.add(new THREE.Points(dotGeo,new THREE.PointsMaterial({color:0xe6b28a,size:.035,transparent:true,opacity:.8})));
  motionMarker=new THREE.Mesh(new THREE.SphereGeometry(.075,18,12),new THREE.MeshBasicMaterial({color:0xffc08d}));motionMarker.add(new THREE.PointLight(0xe68a52,1.2,2));scene.add(motionMarker);
  const stars = new Float32Array(260*3); for(let i=0;i<260;i++){stars[i*3]=(Math.random()-.5)*34;stars[i*3+1]=Math.random()*11+1;stars[i*3+2]=(Math.random()-.5)*28-4;} const dustGeo=new THREE.BufferGeometry();dustGeo.setAttribute("position",new THREE.BufferAttribute(stars,3));dustField=new THREE.Points(dustGeo,new THREE.PointsMaterial({color:0xe4c9a9,size:.024,transparent:true,opacity:.52}));scene.add(dustField);
  addEventListener("resize", resize); addEventListener("pointermove", onPointer, { passive: true }); addEventListener("scroll", updateScrollTarget, { passive: true }); updateScrollTarget(); resize();
  // The DOM story sits above the transparent canvas. Listen at document level
  // so the car remains draggable even when the pointer starts over editorial text.
  document.addEventListener("pointerdown",beginOrbit);window.addEventListener("pointermove",moveOrbit);window.addEventListener("pointerup",endOrbit);window.addEventListener("pointercancel",endOrbit);canvas.addEventListener("wheel",zoomWheel,{passive:false});
  raf = requestAnimationFrame(frame);
  new GLTFLoader().load("/assets/f12026.glb", (gltf) => {
    car = gltf.scene;
    car.traverse((object) => { if (object instanceof THREE.Mesh) { object.castShadow = true; object.receiveShadow = true; if (object.material instanceof THREE.MeshStandardMaterial) { object.material.envMapIntensity = 1.15; } } });
    const box = new THREE.Box3().setFromObject(car); const size=box.getSize(new THREE.Vector3()); const center=box.getCenter(new THREE.Vector3()); const scale=5.1/Math.max(size.x,size.y,size.z); car.scale.setScalar(scale); car.position.set(-center.x*scale, -box.min.y*scale+.13, -center.z*scale); car.rotation.y = Math.PI * .72; scene.add(car);car.updateMatrixWorld(true);
    const componentNames=["BODY","WHEEL_LF","WHEEL_RF","WHEEL_LR","WHEEL_RR","SUSP_LF","SUSP_RF","SUSP_LR","SUSP_RR","WING_REAR_1","WING_REAR_2","FRONTWINGMOVING_FL_1","FRONTWINGMOVING_FR_1"];
    carParts=componentNames.flatMap((name,index)=>{const object=car!.getObjectByName(name);if(!object)return[];const bounds=new THREE.Box3().setFromObject(object);const local=car!.worldToLocal(bounds.getCenter(new THREE.Vector3()));let direction=local.clone();if(direction.length()<.18){const sign=index%2?1:-1;direction.set(index>8?0:sign,index===0?.75:.1,index>8?sign:sign)}direction.normalize();const strength=name==="BODY"?.82:name.startsWith("WHEEL")?1.35:name.startsWith("WING")||name.startsWith("FRONTWING")?1.7:1.1;return[{object,position:object.position.clone(),quaternion:object.quaternion.clone(),offset:direction.multiplyScalar(strength),phase:index*.83}]});
    setLoader("WORLD VEHICLE READY"); window.setTimeout(()=>$("loader").classList.add("hide"),320);
  }, (event) => { if(event.total) setLoader(`LOADING VEHICLE MODEL · ${Math.round(event.loaded/event.total*100)}%`); }, () => {
    const fallback = makeFallbackCar(); scene.add(fallback); car=fallback; setLoader("PROCEDURAL VEHICLE READY"); window.setTimeout(()=>$("loader").classList.add("hide"),320);
    showToast("The detailed car asset could not load; showing the built-in 3D vehicle fallback.");
  });
}
function makeFallbackCar(){
  const group=new THREE.Group(); const body=new THREE.Mesh(new THREE.BoxGeometry(3.4,.42,1.3),new THREE.MeshPhysicalMaterial({color:0xb75b34,metalness:.55,roughness:.28,clearcoat:1}));body.position.y=.48;group.add(body);
  const nose=new THREE.Mesh(new THREE.ConeGeometry(.37,2.4,4),new THREE.MeshPhysicalMaterial({color:0xd09a69,metalness:.4,roughness:.28}));nose.rotation.z=-Math.PI/2;nose.position.set(2.65,.42,0);group.add(nose);
  const cockpit=new THREE.Mesh(new THREE.SphereGeometry(.52,32,20),new THREE.MeshPhysicalMaterial({color:0x20262b,metalness:.7,roughness:.16,clearcoat:1}));cockpit.scale.set(1,.62,.8);cockpit.position.set(-.15,.86,0);group.add(cockpit);
  for(const x of [-1.12,1.05])for(const z of [-.82,.82]){const tire=new THREE.Mesh(new THREE.CylinderGeometry(.37,.37,.23,32),new THREE.MeshStandardMaterial({color:0x111110,roughness:.75}));tire.rotation.x=Math.PI/2;tire.position.set(x,.38,z);group.add(tire)}
  const wing=new THREE.Mesh(new THREE.BoxGeometry(.2,.08,2.15),new THREE.MeshStandardMaterial({color:0x25211c,metalness:.6}));wing.position.set(-1.85,.82,0);group.add(wing);group.rotation.y=Math.PI*.72;return group;
}
function textSprite(text:string){
  const canvas=document.createElement("canvas");canvas.width=768;canvas.height=128;const ctx=canvas.getContext("2d");if(!ctx)return null;ctx.clearRect(0,0,768,128);ctx.fillStyle="rgba(18,16,13,.76)";ctx.fillRect(0,18,760,84);ctx.strokeStyle="rgba(223,154,102,.8)";ctx.strokeRect(.5,18.5,759,83);ctx.fillStyle="#eee7db";ctx.font="500 30px monospace";ctx.textBaseline="middle";ctx.fillText(text,18,60);const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=THREE.SRGBColorSpace;const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:texture,transparent:true,depthWrite:false}));sprite.scale.set(3.8,.64,1);return sprite;
}
function buildCapabilityScene(){
  if(!scene||!ggv)return;capabilityScene=new THREE.Group();capabilityScene.position.set(3.55,.75,-1.15);scene.add(capabilityScene);const axisMat=new THREE.LineBasicMaterial({color:0xb3a794,transparent:true,opacity:.48});const gridMat=new THREE.LineBasicMaterial({color:0xa6927d,transparent:true,opacity:.13});
  const addLine=(points:THREE.Vector3[],material:THREE.Material)=>capabilityScene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),material));
  addLine([new THREE.Vector3(-2.5,0,0),new THREE.Vector3(2.8,0,0)],axisMat);addLine([new THREE.Vector3(-2.5,0,0),new THREE.Vector3(-2.5,3.5,0)],axisMat);
  for(let i=1;i<=4;i++){const y=i*.7;addLine([new THREE.Vector3(-2.5,y,0),new THREE.Vector3(2.8,y,0)],gridMat)}
  const speeds=ggv.envelope.speed_mps;const maxSpeed=Math.max(...speeds);const samples=speeds.map((speed,index)=>({speed,acc:ggv.envelope.lateral_max_mps2[index]}));const valid=samples.filter(point=>point.acc!==null).map(point=>new THREE.Vector3(-2.5+(point.speed/maxSpeed)*5.3,(point.acc??0)/50*3.5,.04));
  // Preserve gaps in the source: never draw a continuous envelope across a
  // speed knot for which World reported no steady-state solution.
  let segment:THREE.Vector3[]=[];const segments:THREE.Vector3[][]=[];for(const point of samples){if(point.acc===null){if(segment.length>1)segments.push(segment);segment=[];continue}segment.push(new THREE.Vector3(-2.5+(point.speed/maxSpeed)*5.3,(point.acc/50)*3.5,.04))}if(segment.length>1)segments.push(segment);for(const points of segments)capabilityScene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineBasicMaterial({color:0xf1a56b,transparent:true,opacity:.95})));
  const validGeometry=new THREE.BufferGeometry().setFromPoints(valid);capabilityScene.add(new THREE.Points(validGeometry,new THREE.PointsMaterial({color:0xffd2a6,size:.105,sizeAttenuation:true})));
  const invalid=ggv.envelope.speed_mps.map((speed,index)=>({speed,acc:ggv.envelope.lateral_max_mps2[index]})).filter(point=>point.acc===null).map(point=>new THREE.Vector3(-2.5+(point.speed/maxSpeed)*5.3,.04,.07));
  if(invalid.length){const gapGeometry=new THREE.BufferGeometry().setFromPoints(invalid);capabilityScene.add(new THREE.Points(gapGeometry,new THREE.PointsMaterial({color:0x969087,size:.085,sizeAttenuation:true})))}
  const title=textSprite("WORLD GGV / LATERAL LIMIT · m/s²");if(title){title.position.set(.05,4.05,.05);capabilityScene.add(title)}const note=textSprite("8 STEADY KNOTS  /  5 NO STEADY POINT");if(note){note.position.set(.05,-.48,.05);capabilityScene.add(note)}
  const xLabel=textSprite(`SPEED · m/s · 0—${maxSpeed}`);if(xLabel){xLabel.position.set(.05,-.94,.05);xLabel.scale.set(2.8,.48,1);capabilityScene.add(xLabel)}
}
function resize(){if(!renderer)return;const w=innerWidth,h=innerHeight;renderer.setSize(w,h,false);camera.aspect=w/h;camera.fov=w<700?43:34;camera.updateProjectionMatrix();const mobile=w<700;if(cameraPath&&mobileCamera!==mobile){mobileCamera=mobile;cameraPath.points[0].set(mobile?8.8:7.2,mobile?5.2:4.4,mobile?17:12.2);cameraPath.updateArcLengths()}updateScrollTarget()}
function onPointer(e:PointerEvent){targetX=(e.clientX/innerWidth-.5)*2;targetY=(e.clientY/innerHeight-.5)*2}
function updateScrollTarget(){const totalScroll=Math.max(1,document.documentElement.scrollHeight-innerHeight);scrollTarget=calculateStoryProgress(scrollY,totalScroll,.67)}
function beginOrbit(event:PointerEvent){if(event.button!==0||(event.target as HTMLElement).closest("button,a,input,select,textarea"))return;dragging=true;document.body.classList.add("orbiting");dragStartX=event.clientX;dragStartY=event.clientY;event.preventDefault()}
function moveOrbit(event:PointerEvent){if(!dragging)return;dragYaw=THREE.MathUtils.clamp(dragYaw+(event.clientX-dragStartX)*.004,-1.2,1.2);dragPitch=THREE.MathUtils.clamp(dragPitch+(event.clientY-dragStartY)*.003,-.48,.48);dragStartX=event.clientX;dragStartY=event.clientY}
function endOrbit(){dragging=false;document.body.classList.remove("orbiting")}
function zoomWheel(event:WheelEvent){if(!event.ctrlKey&&!event.shiftKey)return;event.preventDefault();cameraZoom=THREE.MathUtils.clamp(cameraZoom+Math.sign(event.deltaY)*.06,.72,1.42)}
function smoothstep(edge0:number,edge1:number,value:number){const x=THREE.MathUtils.clamp((value-edge0)/(edge1-edge0),0,1);return x*x*(3-2*x)}
function updateSceneCaption(progress:number){
  const stage=progress<.18?["01 / ASSEMBLED SYSTEM","World vehicle · simulation context"]:progress<.39?["02 / CAPABILITY INPUT","World GGV · modelled simulator data"]:progress<.76?["03 / MODEL COMPONENTS","Aero · suspension · tyres · load transfer"]:progress<.9?["04 / SOLVER PASS","Change a parameter · inspect the response"]:["05 / TRACEABLE RESULT","Modelled output · source hash attached"];
  const key=stage.join("|");if(key===lastSceneStage)return;lastSceneStage=key;$("scene-stage").textContent=stage[0];$("scene-description").textContent=stage[1];
}
function frame(time:number){
  raf=requestAnimationFrame(frame);const dt=lastFrame?Math.min((time-lastFrame)/1000,.05):.016;lastFrame=time;const blend=1-Math.exp(-dt*(reduced?60:5.8));
  pointerX+=(targetX-pointerX)*Math.min(1,dt*2.4);pointerY+=(targetY-pointerY)*Math.min(1,dt*2.4);scrollProgress+=(scrollTarget-scrollProgress)*(reduced?1:blend);
  const progress=THREE.MathUtils.clamp(scrollProgress,0,1);const lookAt=targetPath.getPointAt(progress);const benchRect=$("experiments").getBoundingClientRect();const benchActive=benchRect.top<innerHeight*.56&&benchRect.bottom>innerHeight*.44&&scrollProgress>=.995;
  if(benchActive){if(!workbenchLocked){workbenchLocked=true;workbenchCameraPosition.copy(camera.position);workbenchLookAt.copy(lookAt);workbenchCarRotation=car?.rotation.y??0}camera.position.copy(workbenchCameraPosition);camera.lookAt(workbenchLookAt);document.body.classList.add("workbench-mode")}else{workbenchLocked=false;document.body.classList.remove("workbench-mode");const spherical=new THREE.Spherical().setFromVector3(cameraPath.getPointAt(progress).sub(lookAt));spherical.radius*=cameraZoom;spherical.theta+=dragYaw+pointerX*.035;spherical.phi=THREE.MathUtils.clamp(spherical.phi+dragPitch-pointerY*.018,.25,Math.PI-.18);camera.position.copy(lookAt).add(new THREE.Vector3().setFromSpherical(spherical));camera.lookAt(lookAt)}
  const explode=benchActive?0:smoothstep(.38,.53,progress)*(1-smoothstep(.76,.88,progress));if(car){car.rotation.y=benchActive?workbenchCarRotation:Math.PI*.72+progress*Math.PI*1.48+(motionPaused||reduced?0:Math.sin(time*.00018)*.025);car.position.y=.13+(benchActive||motionPaused||reduced?0:Math.sin(time*.0009)*.025);carParts.forEach(part=>{part.object.position.copy(part.position).addScaledVector(part.offset,explode);part.object.quaternion.copy(part.quaternion);if(!benchActive&&!motionPaused&&!reduced)part.object.rotation.y+=Math.sin(time*.00045+part.phase)*.018*explode})}
  updateSceneCaption(progress);
  if(capabilityScene){const reveal=smoothstep(.14,.24,progress)*(1-smoothstep(.39,.49,progress));capabilityScene.visible=reveal>.002;capabilityScene.scale.setScalar(.76+.24*reveal);capabilityScene.rotation.y=(1-reveal)*.16}
  if(!motionPaused&&!reduced&&!benchActive){orbitRing.rotation.z=time*.00009;warmLight.intensity=22+Math.sin(time*.0007)*3;motionMarker.position.copy(trackCurve.getPointAt((time*.000025+progress*.28)%1));dustField.rotation.y=time*.000012}
  const fill=$("story-progress-fill");if(fill)fill.style.height=`${progress*90}px`;const active=[...document.querySelectorAll<HTMLElement>(".section-pad")].find(section=>{const r=section.getBoundingClientRect();return r.top<innerHeight*.56&&r.bottom>innerHeight*.44});if(active){const label=active.querySelector(".section-index span")?.textContent??"01 — THE MODEL";const output=$("story-progress-label");if(output)output.textContent=label;document.querySelectorAll(".section-pad").forEach(el=>el.classList.toggle("is-active",el===active))}
  renderer.render(scene,camera);
}

function drawChart(canvas:HTMLCanvasElement, points:{x:number;y:number;valid:boolean}[], options:{yMax?:number;labels?:boolean;color?:string}={}){
  const rect=canvas.getBoundingClientRect();const dpr=Math.min(devicePixelRatio||1,2);if(rect.width<4)return;canvas.width=Math.round(rect.width*dpr);canvas.height=Math.round(rect.height*dpr);const ctx=canvas.getContext("2d");if(!ctx)return;ctx.scale(dpr,dpr);const w=rect.width,h=rect.height,pad={l:38,r:12,t:16,b:28};const pw=w-pad.l-pad.r,ph=h-pad.t-pad.b;
  ctx.clearRect(0,0,w,h);ctx.font="14px 'Share Tech Mono',monospace";ctx.strokeStyle="rgba(238,231,219,.18)";ctx.fillStyle="#d7cdbd";ctx.lineWidth=1;
  for(let i=0;i<=4;i++){const y=pad.t+ph*i/4;ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();const max=options.yMax??50;ctx.fillText(`${(max*(1-i/4)).toFixed(0)}`,5,y+3)}
  const xMin=Math.min(...points.map(p=>p.x)),xMax=Math.max(...points.map(p=>p.x));const yMax=options.yMax??50;
  const segments:{x:number;y:number}[][]=[];let segment:{x:number;y:number}[]=[];for(const point of points){if(!point.valid){if(segment.length){segments.push(segment);segment=[];}continue;}segment.push({x:pad.l+(point.x-xMin)/Math.max(xMax-xMin,1)*pw,y:pad.t+ph-(point.y/yMax)*ph});}if(segment.length)segments.push(segment);
  for(const line of segments){ctx.beginPath();line.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.strokeStyle=options.color??"#e39b69";ctx.lineWidth=2.2;ctx.shadowColor=options.color??"#e39b69";ctx.shadowBlur=12;ctx.stroke();ctx.shadowBlur=0;line.forEach(p=>{ctx.beginPath();ctx.arc(p.x,p.y,2.4,0,Math.PI*2);ctx.fillStyle="#f2d0ad";ctx.fill()})}
  if(options.labels!==false){ctx.fillStyle="#a69d90";ctx.fillText(`${xMin} m/s`,pad.l,h-6);ctx.textAlign="right";ctx.fillText(`${xMax} m/s`,w-pad.r,h-6);ctx.textAlign="left"}
}
function renderEvidence(){
  if(scene&&!capabilityScene)buildCapabilityScene();
  const lateral=ggv.envelope.speed_mps.map((speed,index)=>({speed,limit:ggv.envelope.lateral_max_mps2[index]}));const valid=lateral.filter(p=>p.limit!==null&&p.limit>=0);const peak=valid.reduce((a,b)=>b.limit!>a.limit!?b:a,valid[0]);
  $("knot-count").textContent=String(lateral.length);$("total-knots").textContent=String(lateral.length);$("valid-knots").textContent=String(valid.length);$("peak-lateral").textContent=peak?`${fmt(peak.limit!,1)} m/s²`:"—";
  $("context-hash").textContent=ggv.context_hash;$("source-hash").textContent="sha256:26c66ce319bceffceff4ac7c8d0c46799b28e4df40c6dc9707ceb043eb3f3347";
  $("verification-state").textContent="HASH VERIFIED";
  const state=$("connection-state");state.textContent="DEMO DATA READY";state.parentElement?.classList.add("demo-connected");
  const points=lateral.map(p=>({x:p.speed,y:p.limit??0,valid:p.limit!==null&&p.limit>=0}));drawChart($("ggv-chart") as HTMLCanvasElement,points,{yMax:50});document.querySelectorAll<HTMLButtonElement>("[data-example]").forEach(button=>button.disabled=false);
}
function currentScreeningConfig(): ScreeningConfig {
  return {
    trackLengthM: Number(($('track-length') as HTMLInputElement).value),
    gripScale: Number(($('grip-scale') as HTMLInputElement).value) / 100,
    vehicleMassKg: Number(($('vehicle-mass') as HTMLInputElement).value),
    downforceScale: Number(($('downforce-scale') as HTMLInputElement).value) / 100,
    dragScale: Number(($('drag-scale') as HTMLInputElement).value) / 100,
    trackProfile: ($('track-profile') as HTMLSelectElement).value as ScreeningConfig['trackProfile'],
    objective: ($('objective') as HTMLSelectElement).value as ScreeningConfig['objective'],
    topKnotPolicy: ($('top-knot') as HTMLSelectElement).value as ScreeningConfig['topKnotPolicy'],
  };
}
function calculatePreview(announce = true){
  try {
    const config = currentScreeningConfig();
    const result = runScreeningModel({ speed_mps: ggv.envelope.speed_mps, lateral_max_mps2: ggv.envelope.lateral_max_mps2 }, config);
    const points = result.speedMps.map((speed, index) => ({ x: index, y: speed, valid: true }));
    const chartMax = Math.max(100, Math.ceil(result.maxSpeedMps / 10) * 10);
    drawChart($('speed-chart') as HTMLCanvasElement, points, { yMax: chartMax, labels: false, color: '#d9c19f' });
    $('result-time').innerHTML = `${fmt(result.estimatedTimeS, 2)}<small> s</small>`;
    $('max-speed').textContent = `${fmt(result.maxSpeedMps, 1)} m/s`;
    $('mean-speed').textContent = `${fmt(result.meanSpeedMps, 1)} m/s`;
    $('energy-index').textContent = fmt(result.energyIndex, 2);
    $('result-kind').textContent = 'LOCAL SCREENING ESTIMATE';
    $('result-caption').textContent = `${config.trackLengthM.toLocaleString()} m representative ${config.trackProfile.replace('_', ' ')} segment · ${config.objective === 'energy' ? 'energy-conscious' : 'lap-time'} objective`;
    $('result-status').textContent = 'CALCULATED';
    $('result-message').textContent = `Uses ${result.validInputKnots} valid World GGV knots and caps at ${fmt(Math.max(...ggv.envelope.speed_mps.filter((_, i) => ggv.envelope.lateral_max_mps2[i] !== null)), 0)} m/s. The 64-point profile is a transparent screening estimate with simplified lateral, acceleration, braking and drag factors. Energy proxy is relative to a 100 m/s reference. This is not a registered QSS run or a real-circuit prediction.`;
    if(announce)showToast(`Screening example complete · ${fmt(result.estimatedTimeS, 2)} s estimate`);
  } catch (error) {
    $('result-status').textContent = 'INPUT REJECTED';
    $('result-message').textContent = String(error);
    if(announce)showToast(String(error));
  }
}
function loadExample(name: string) {
  const assign = (id: string, value: string) => { ($(id) as HTMLInputElement | HTMLSelectElement).value = value; };
  assign('top-knot','cap_at_last_valid');
  if (name === 'high_speed') {
    assign('track-profile', 'high_speed'); assign('track-length', '3000'); assign('grip-scale', '100');
    assign('vehicle-mass', '800'); assign('downforce-scale', '90'); assign('drag-scale', '85'); assign('objective', 'lap_time');
  } else if (name === 'energy') {
    assign('track-profile', 'balanced'); assign('track-length', '1800'); assign('grip-scale', '95');
    assign('vehicle-mass', '760'); assign('downforce-scale', '110'); assign('drag-scale', '90'); assign('objective', 'energy');
  } else {
    assign('track-profile', 'balanced'); assign('track-length', '1200'); assign('grip-scale', '100');
    assign('vehicle-mass', '800'); assign('downforce-scale', '100'); assign('drag-scale', '100'); assign('objective', 'lap_time');
  }
  updateControlReadouts();
}
function updateControlReadouts() {
  $('length-output').textContent = `${Number(($('track-length') as HTMLInputElement).value).toLocaleString()} m`;
  $('grip-output').textContent = `${($('grip-scale') as HTMLInputElement).value}%`;
  $('mass-output').textContent = `${($('vehicle-mass') as HTMLInputElement).value} kg`;
  $('downforce-output').textContent = `${($('downforce-scale') as HTMLInputElement).value}%`;
  $('drag-output').textContent = `${($('drag-scale') as HTMLInputElement).value}%`;
}
async function submitPlatform(){
  const button=$("submit-platform") as HTMLButtonElement;button.disabled=true;const note=$("result-message");const state=$("connection-state");state.textContent="CONNECTING TO PLATFORM";
  try{
    const [graphResponse,health]=await Promise.all([fetch("/api/v1/lab/graphs"),fetch("/api/v1/health")]);if(!health.ok||!graphResponse.ok)throw new Error("Platform API did not return ready status");const catalog=await graphResponse.json();const graph=(catalog.graphs??[]).find((item:Record<string,any>)=>item.graph_id==="world_ggv_to_qss");if(!graph)throw new Error("Registered world_ggv_to_qss graph is not available");
    const idempotency=`halo-spark-${crypto.randomUUID()}`;const payload={target_system:"lab",run_request:{schema_version:"1.0",request_id:`req_${crypto.randomUUID()}`,run_id:{value:null,reason:"Minted by platform"},external_refs:{},kind:graph.kind,engine:{name:graph.engine,version:"1"},fidelity:graph.fidelity,mode:"NOT_APPLICABLE",cut:{mode:"NOT_APPLICABLE",event_id:null,session_id:null,lap_number:null},scenario:{track_id:null,laps:null,cars:null,track_length_m:1200,native_argv:[],native_request:{program:graph.graph_id,graph_id:graph.graph_id,graph_version:graph.version,parameters:{top_knot_policy:($("top-knot") as HTMLSelectElement).value,integrator:"implicit_trapezoid"}}},configuration:catalog.configuration,inputs:catalog.input_artifacts.map(({relpath,sha256,size_bytes,media_type}:Record<string,any>)=>({relpath,sha256,size_bytes,media_type})),execution:{seed:0,replicate_count:1,max_runtime_s:120,resource_profile:"local-small",output_profile:"summary"},solver:{name:"qss",version:"1",options:{integrator:"implicit_trapezoid"}},world_commit:{value:null,reason:"Source commit is recorded in pinned input"},parent_run_id:{value:null,reason:"No parent run"},created_at_utc:null,notes:"Submitted by standalone Halo Spark workbench. Input source is a checksum-pinned MODELLED World GGV capability export."}};
    const response=await fetch("/api/v1/runs",{method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":idempotency},body:JSON.stringify(payload)});const result=await response.json();if(!response.ok)throw new Error(result.message??`Run submission failed (${response.status})`);
    state.textContent="PLATFORM CONNECTED";$("result-kind").textContent="REGISTERED GRAPH RUN";$("result-status").textContent="QUEUED";note.textContent=`Rust accepted ${result.run_id}. Job ${result.job_id??"created"}; following the Python Lab execution…`;showToast(`Platform accepted run ${result.run_id}`);
    let terminalRun:Record<string,any>|null=null;
    for(let attempt=0;attempt<120;attempt++){
      await new Promise(resolve=>window.setTimeout(resolve,1000));
      const runResponse=await fetch(`/api/v1/runs/${encodeURIComponent(result.run_id)}`);if(!runResponse.ok)throw new Error(`Run status request failed (${runResponse.status})`);const run=await runResponse.json();
      const execution=run.status?.execution??"UNKNOWN";$("result-status").textContent=execution;note.textContent=`Run ${result.run_id} · execution ${execution.toLowerCase()} · job ${result.job_id??"registered"}.`;
      if(["SUCCEEDED","FAILED","CANCELLED"].includes(execution)){terminalRun=run;break;}
    }
    if(terminalRun){
      const execution=terminalRun.status?.execution??"UNKNOWN";$("result-status").textContent=execution;
      if(execution==="SUCCEEDED"){
        const artifactResponse=await fetch(`/api/v1/runs/${encodeURIComponent(result.run_id)}/artifacts`);if(!artifactResponse.ok)throw new Error(`Artifact manifest request failed (${artifactResponse.status})`);const artifactList=await artifactResponse.json();
        const loaded=await Promise.all((artifactList.artifacts??[]).map(async(artifact:Record<string,any>)=>{const r=await fetch(`/api/v1/artifacts/${encodeURIComponent(artifact.artifact_id)}`);if(!r.ok)throw new Error(`Artifact ${artifact.artifact_id} could not be retrieved`);return r.json()}));
        const artifact=loaded.map(item=>item.content).find(content=>content?.outputs);const outputs=artifact?.outputs;
        if(outputs){if(typeof outputs.lap_time_s==="number")$("result-time").innerHTML=`${fmt(outputs.lap_time_s,2)}<small> s</small>`;if(typeof outputs.max_speed_mps==="number")$("max-speed").textContent=`${fmt(outputs.max_speed_mps,1)} m/s`;if(Array.isArray(outputs.speed_mps)&&outputs.speed_mps.length>1){const values=outputs.speed_mps.filter((value:unknown):value is number=>typeof value==="number"&&Number.isFinite(value));const mean=values.reduce((sum:number,value:number)=>sum+value,0)/Math.max(values.length,1);$("mean-speed").textContent=`${fmt(mean,1)} m/s`;drawChart($("speed-chart") as HTMLCanvasElement,values.map((value:number,index:number)=>({x:index,y:value,valid:true})),{yMax:Math.max(100,Math.ceil(Math.max(...values)/10)*10),labels:false,color:"#d9c19f"})}$("result-kind").textContent="RUST → PYTHON · REGISTERED OUTPUT";note.textContent=`Platform execution succeeded. Retrieved ${loaded.length} registered artifact(s). Run ${result.run_id}.`;
        }else{note.textContent=`Platform execution succeeded for ${result.run_id}. ${loaded.length} artifact(s) retrieved; this graph result did not expose the expected outputs object.`}
      }else{note.textContent=`Platform run ${execution.toLowerCase()}: ${result.run_id}. Inspect its run manifest in the Rust platform.`}
    }else{$("result-status").textContent="STILL RUNNING";note.textContent=`Run ${result.run_id} is still running after 120 seconds. Refresh the platform run list to continue monitoring.`}
  }catch(error){state.textContent="DEMO DATA READY";$("result-status").textContent="PLATFORM OFFLINE";note.textContent=`Live Rust submission unavailable: ${String(error)}. Your local preview and World evidence still work; start the Rust platform on 127.0.0.1:8080 to submit a real job.`;showToast("Rust platform is offline. Local preview remains available.")}
  finally{button.disabled=false}
}
async function loadEvidence(){
  try{const response=await fetch("/data/world-ggv-capability.json");if(!response.ok)throw new Error("World GGV source artifact is missing");const raw=await response.text();ggv=JSON.parse(raw) as Ggv;const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(raw));const hex=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,"0")).join("");if(hex!=="26c66ce319bceffceff4ac7c8d0c46799b28e4df40c6dc9707ceb043eb3f3347")throw new Error("World GGV checksum does not match pinned evidence");renderEvidence();($("preview-run") as HTMLButtonElement).disabled=false;($("submit-platform") as HTMLButtonElement).disabled=false;return true}catch(error){$("verification-state").textContent="EVIDENCE LOAD FAILED";$("context-hash").textContent=String(error);$("result-message").textContent=`World input could not load: ${String(error)}`;return false}
}
function bind(){
  document.querySelectorAll<HTMLElement>("[data-scroll]").forEach(el=>el.addEventListener("click",()=>document.querySelector(el.dataset.scroll!)?.scrollIntoView({behavior:reduced?"instant":"smooth"})));
  $("menu-toggle").addEventListener("click",()=>{const nav=document.querySelector(".nav nav")!;nav.classList.toggle("open")});document.querySelectorAll(".nav nav a").forEach(a=>a.addEventListener("click",()=>document.querySelector(".nav nav")?.classList.remove("open")));
  const motion=$("motion-toggle");motion.addEventListener("click",()=>{motionPaused=!motionPaused;motion.setAttribute("aria-pressed",String(motionPaused));motion.textContent=motionPaused?"▶  RESUME MOTION":"Ⅱ  PAUSE MOTION"});
  $("zoom-in").addEventListener("click",()=>{cameraZoom=THREE.MathUtils.clamp(cameraZoom-.1,.72,1.42)});$("zoom-out").addEventListener("click",()=>{cameraZoom=THREE.MathUtils.clamp(cameraZoom+.1,.72,1.42)});
  ["track-length","grip-scale","vehicle-mass","downforce-scale","drag-scale"].forEach(id=>$(id).addEventListener("input",()=>{updateControlReadouts();if(typeof ggv!=="undefined")calculatePreview(false)}));
  ["track-profile","objective","top-knot"].forEach(id=>$(id).addEventListener("change",()=>{if(typeof ggv!=="undefined")calculatePreview(false)}));
  document.querySelectorAll<HTMLButtonElement>("[data-example]").forEach(button=>button.addEventListener("click",()=>{loadExample(button.dataset.example??"balanced");calculatePreview()}));
  const workbench=$("experiments");workbench.addEventListener("focusin",()=>document.body.classList.add("workbench-engaged"));workbench.addEventListener("focusout",event=>{if(!workbench.contains(event.relatedTarget as Node|null))document.body.classList.remove("workbench-engaged")});workbench.addEventListener("pointerdown",event=>{if((event.target as HTMLElement).closest("button,input,select"))document.body.classList.add("workbench-engaged")});workbench.addEventListener("pointerleave",()=>{if(!workbench.contains(document.activeElement))document.body.classList.remove("workbench-engaged")});
  $("preview-run").addEventListener("click",()=>calculatePreview());$("submit-platform").addEventListener("click",()=>void submitPlatform());window.addEventListener("resize",()=>{if(ggv)drawChart($("ggv-chart") as HTMLCanvasElement,ggv.envelope.speed_mps.map((speed,i)=>({x:speed,y:ggv.envelope.lateral_max_mps2[i]??0,valid:ggv.envelope.lateral_max_mps2[i]!==null})),{yMax:50})});
}
bind();
try{createScene()}catch(error){console.error("3D stage unavailable",error);$("loader-state").textContent="3D STAGE UNAVAILABLE · TRY A WEBGL BROWSER";window.setTimeout(()=>$("loader").classList.add("hide"),1500)}
void loadEvidence();
window.addEventListener("beforeunload",()=>{cancelAnimationFrame(raf);renderer?.dispose()},{once:true});
