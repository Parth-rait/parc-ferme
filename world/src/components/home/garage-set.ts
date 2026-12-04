// New in Parc Fermé (design): the Garage's room, an F1 team garage round the showroom car (after photos of the teams'
// pit garages: a glossy grey epoxy floor with the car's box marked out, graphite wall panels with the team's colour
// band and name board, light panels in the ceiling, a monitor gantry, tyre stacks in their blankets, tool cabinets, and
// the pit lane through the open front). Procedural and cheap: plain shapes, a few canvas textures, no files. Looks only.
import * as THREE from "three";

/** Room bounds (m): the car stands at the origin, nose to +Z (the pit lane) */
export const GARAGE_HALF_WIDTH = 8.5;
export const GARAGE_BACK = -8.5;
const FRONT = 8.5;
const HEIGHT = 4.4;

export interface GarageSet {
  group: THREE.Group;
  /** Team colour (CSS) and the name on the board */
  setTeam: (colour: string, name: string) => void;
  dispose: () => void;
}

function canvasTexture(w: number, h: number, draw: (c: CanvasRenderingContext2D) => void, repeat?: [number, number]): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (ctx) draw(ctx);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  if (repeat) {
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeat[0], repeat[1]);
  }
  return tex;
}

export function buildGarageSet(teamColour: string, teamName: string): GarageSet {
  const group = new THREE.Group();
  group.name = "PF_GARAGE";
  const disposables: { dispose: () => void }[] = [];
  const keep = <T extends { dispose: () => void }>(x: T): T => {
    disposables.push(x);
    return x;
  };
  const team = new THREE.Color(teamColour);
  /** Materials in the team's colour, recoloured by setTeam */
  const teamMats: THREE.MeshStandardMaterial[] = [];
  const teamMat = (opts: THREE.MeshStandardMaterialParameters = {}) => {
    const m = keep(new THREE.MeshStandardMaterial({ color: team, roughness: 0.45, ...opts }));
    m.userData.glows = opts.emissive !== undefined;
    teamMats.push(m);
    return m;
  };
  const box = (w: number, h: number, d: number, mat: THREE.Material, x: number, y: number, z: number, shadow = false) => {
    const m = new THREE.Mesh(keep(new THREE.BoxGeometry(w, h, d)), mat);
    m.position.set(x, y, z);
    m.castShadow = shadow;
    m.receiveShadow = true;
    group.add(m);
    return m;
  };
  const plane = (w: number, h: number, mat: THREE.Material) => {
    const m = new THREE.Mesh(keep(new THREE.PlaneGeometry(w, h)), mat);
    m.receiveShadow = true;
    group.add(m);
    return m;
  };

  // Floor: grey epoxy, glossy, with faint trowel speckle and white service lines
  const floorTex = keep(
    canvasTexture(1024, 1024, (c) => {
      c.fillStyle = "rgb(27,29,32)";
      c.fillRect(0, 0, 1024, 1024);
      for (let i = 0; i < 9000; i++) {
        const v = 22 + Math.random() * 14;
        c.fillStyle = `rgba(${v},${v + 2},${v + 6},0.5)`;
        c.fillRect(Math.random() * 1024, Math.random() * 1024, 2, 2);
      }
      // A walkway line each side and the pit-lane threshold (the floor is 17 m: 60 px a metre)
      c.fillStyle = "rgba(225,225,225,0.7)";
      for (const x of [512 - 4.6 * 60, 512 + 4.6 * 60]) c.fillRect(x - 3, 0, 6, 1024);
      c.fillRect(0, 1024 - 0.4 * 60, 1024, 8);
    })
  );
  const floor = plane(
    GARAGE_HALF_WIDTH * 2,
    FRONT - GARAGE_BACK,
    keep(new THREE.MeshPhysicalMaterial({ map: floorTex, roughness: 0.42, metalness: 0, clearcoat: 0.6, clearcoatRoughness: 0.12, envMapIntensity: 0.35 }))
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(0, 0, (FRONT + GARAGE_BACK) / 2);
  // The car's box, in the team colour
  const line = teamMat({ roughness: 0.5 });
  for (const [w, d, x, z] of [
    [2.9, 0.07, 0, 3.4],
    [2.9, 0.07, 0, -2.9],
    [0.07, 6.3, 1.45, 0.25],
    [0.07, 6.3, -1.45, 0.25],
  ] as const) {
    const m = plane(w, d, line);
    m.rotation.x = -Math.PI / 2;
    m.position.set(x, 0.003, z);
  }

  // Walls: graphite panels with seams, a team band at waist height and a lit band up top
  const panelTex = (rx: number) =>
    keep(
      canvasTexture(
        256,
        256,
        (c) => {
          c.fillStyle = "rgb(30,32,36)";
          c.fillRect(0, 0, 256, 256);
          c.fillStyle = "rgb(14,15,17)";
          c.fillRect(0, 0, 3, 256);
          c.fillRect(0, 0, 256, 3);
          c.fillStyle = "rgba(255,255,255,0.03)";
          c.fillRect(3, 3, 253, 120);
        },
        [rx, 3]
      )
    );
  const wallMat = (rx: number) => keep(new THREE.MeshStandardMaterial({ map: panelTex(rx), roughness: 0.6, metalness: 0.1 }));
  const back = plane(GARAGE_HALF_WIDTH * 2, HEIGHT, wallMat(14));
  back.position.set(0, HEIGHT / 2, GARAGE_BACK);
  for (const s of [-1, 1]) {
    const side = plane(FRONT - GARAGE_BACK, HEIGHT, wallMat(14));
    side.rotation.y = (-s * Math.PI) / 2;
    side.position.set(s * GARAGE_HALF_WIDTH, HEIGHT / 2, (FRONT + GARAGE_BACK) / 2);
    const band = box(0.04, 0.22, FRONT - GARAGE_BACK, teamMat({ emissive: team, emissiveIntensity: 0.25 }), s * (GARAGE_HALF_WIDTH - 0.03), 1.25, (FRONT + GARAGE_BACK) / 2);
    band.receiveShadow = false;
    box(0.05, 0.6, FRONT - GARAGE_BACK, teamMat({ emissive: team, emissiveIntensity: 0.55, roughness: 0.3 }), s * (GARAGE_HALF_WIDTH - 0.03), HEIGHT - 0.45, (FRONT + GARAGE_BACK) / 2);
  }
  box(GARAGE_HALF_WIDTH * 2, 0.22, 0.04, teamMat({ emissive: team, emissiveIntensity: 0.25 }), 0, 1.25, GARAGE_BACK + 0.03);

  // The team's name board on the back wall
  let boardName = "";
  const boardCanvas = document.createElement("canvas");
  boardCanvas.width = 1024;
  boardCanvas.height = 160;
  const boardTex = keep(new THREE.CanvasTexture(boardCanvas));
  boardTex.colorSpace = THREE.SRGBColorSpace;
  const drawBoard = () => {
    const c = boardCanvas.getContext("2d");
    if (!c) return;
    c.fillStyle = "rgb(12,13,15)";
    c.fillRect(0, 0, 1024, 160);
    c.fillStyle = `#${team.getHexString()}`;
    c.fillRect(0, 148, 1024, 12);
    c.fillStyle = "rgb(244,244,244)";
    c.font = "italic 800 84px 'Big Shoulders Display', 'Bahnschrift', 'Arial Narrow', sans-serif";
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.fillText(boardName.toUpperCase(), 512, 76, 960);
    boardTex.needsUpdate = true;
  };
  const board = plane(6.4, 1.0, keep(new THREE.MeshStandardMaterial({ map: boardTex, emissiveMap: boardTex, emissive: 0xffffff, emissiveIntensity: 0.55, roughness: 0.5 })));
  board.position.set(0, 3.35, GARAGE_BACK + 0.05);

  // Ceiling with light panels (single sided, facing down: the top view sees through)
  const ceiling = plane(GARAGE_HALF_WIDTH * 2, FRONT - GARAGE_BACK, keep(new THREE.MeshStandardMaterial({ color: 0x15161a, roughness: 0.9 })));
  ceiling.rotation.x = Math.PI / 2;
  ceiling.position.set(0, HEIGHT, (FRONT + GARAGE_BACK) / 2);
  const lamp = keep(new THREE.MeshBasicMaterial({ color: new THREE.Color(0xffffff).multiplyScalar(2.2) }));
  for (const x of [-4.5, 0, 4.5]) {
    for (const z of [-5.5, -1.5, 2.5, 6.5]) {
      const m = plane(2.2, 0.45, lamp);
      m.rotation.x = Math.PI / 2;
      m.position.set(x, HEIGHT - 0.01, z);
    }
  }

  // Monitor gantry over the back of the car: a beam on two posts, three timing screens tipped down
  const metal = keep(new THREE.MeshStandardMaterial({ color: 0x2a2c31, roughness: 0.4, metalness: 0.7 }));
  box(7.2, 0.14, 0.14, metal, 0, 2.95, -6.6);
  for (const x of [-3.55, 3.55]) box(0.12, 2.95, 0.12, metal, x, 1.475, -6.6);
  const screenTex = keep(
    canvasTexture(512, 300, (c) => {
      c.fillStyle = "rgb(6,10,18)";
      c.fillRect(0, 0, 512, 300);
      c.font = "600 22px 'Bahnschrift', 'Arial Narrow', sans-serif";
      for (let r = 0; r < 9; r++) {
        const y = 26 + r * 30;
        c.fillStyle = r === 0 ? "rgb(255,210,40)" : "rgba(230,236,245,0.85)";
        c.fillText(r === 0 ? "LAP   S1      S2      S3      TYRE" : `${String(r).padStart(2, "0")}    ${(28 + Math.random() * 2).toFixed(3)}  ${(31 + Math.random() * 2).toFixed(3)}  ${(24 + Math.random() * 2).toFixed(3)}   M`, 16, y);
        if (r > 0) {
          c.fillStyle = r % 3 === 0 ? "rgb(180,70,255)" : "rgb(40,200,90)";
          c.fillRect(488, y - 14, 10, 14);
        }
      }
    })
  );
  const screenMat = keep(new THREE.MeshBasicMaterial({ map: screenTex, color: new THREE.Color(0xffffff).multiplyScalar(1.1) }));
  for (const x of [-2.3, 0, 2.3]) {
    box(1.16, 0.7, 0.06, metal, x, 2.55, -6.62);
    const s = plane(1.08, 0.63, screenMat);
    s.position.set(x, 2.55, -6.585);
  }

  // Tool cabinets along the back wall: dark bodies with drawer lines, a team-colour lid
  const drawerTex = keep(
    canvasTexture(256, 160, (c) => {
      c.fillStyle = "rgb(38,40,45)";
      c.fillRect(0, 0, 256, 160);
      c.fillStyle = "rgb(18,19,22)";
      for (let y = 26; y < 160; y += 26) c.fillRect(0, y, 256, 3);
      c.fillStyle = "rgb(150,154,160)";
      for (let y = 10; y < 160; y += 26) c.fillRect(96, y, 64, 4);
    })
  );
  const cabinet = keep(new THREE.MeshStandardMaterial({ map: drawerTex, roughness: 0.45, metalness: 0.5 }));
  const lid = teamMat({ roughness: 0.35 });
  for (const x of [-6.6, -5.0, 5.0, 6.6]) {
    box(1.5, 1.0, 0.65, cabinet, x, 0.5, GARAGE_BACK + 0.4, true);
    box(1.52, 0.04, 0.67, lid, x, 1.02, GARAGE_BACK + 0.4);
  }

  // Tyre stacks in their blankets (four tyres each) down both sides
  const blanketTex = keep(
    canvasTexture(64, 256, (c) => {
      c.fillStyle = "rgb(255,255,255)";
      c.fillRect(0, 0, 64, 256);
      c.fillStyle = "rgb(20,20,22)";
      for (let i = 0; i < 4; i++) c.fillRect(0, i * 64, 64, 8);
    })
  );
  const blanket = teamMat({ map: blanketTex, roughness: 0.85 });
  const rubber = keep(new THREE.MeshStandardMaterial({ color: 0x111113, roughness: 0.9 }));
  const stackGeo = keep(new THREE.CylinderGeometry(0.37, 0.37, 1.2, 32, 1, true));
  const capGeo = keep(new THREE.CylinderGeometry(0.36, 0.36, 0.04, 32));
  for (const s of [-1, 1]) {
    for (const z of [-4.2, -3.35, 3.0, 3.85]) {
      const stack = new THREE.Mesh(stackGeo, blanket);
      stack.position.set(s * 6.9, 0.6, z);
      stack.castShadow = stack.receiveShadow = true;
      const cap = new THREE.Mesh(capGeo, rubber);
      cap.position.set(s * 6.9, 1.21, z);
      group.add(stack, cap);
    }
    // A wheel trolley rail by the stacks
    box(0.06, 0.9, 2.2, metal, s * 6.2, 0.45, -3.8);
  }

  // The pit lane beyond the open front: asphalt, the lane's white line, a pit wall
  const asphalt = plane(60, 26, keep(new THREE.MeshStandardMaterial({ color: 0x1b1c1f, roughness: 0.95 })));
  asphalt.rotation.x = -Math.PI / 2;
  asphalt.position.set(0, -0.005, FRONT + 13);
  const white = keep(new THREE.MeshStandardMaterial({ color: 0xdedede, roughness: 0.7 }));
  const laneLine = plane(60, 0.15, white);
  laneLine.rotation.x = -Math.PI / 2;
  laneLine.position.set(0, 0.002, FRONT + 4.5);
  box(60, 1.1, 0.4, keep(new THREE.MeshStandardMaterial({ color: 0x2c2e33, roughness: 0.8 })), 0, 0.55, FRONT + 11);
  // The door frame and the garages either side
  box(0.5, HEIGHT, 0.5, metal, -GARAGE_HALF_WIDTH + 0.25, HEIGHT / 2, FRONT);
  box(0.5, HEIGHT, 0.5, metal, GARAGE_HALF_WIDTH - 0.25, HEIGHT / 2, FRONT);
  box(GARAGE_HALF_WIDTH * 2, 0.5, 0.5, metal, 0, HEIGHT - 0.25, FRONT);

  const setTeam = (colour: string, name: string) => {
    team.set(colour);
    for (const m of teamMats) {
      m.color.copy(team);
      if (m.userData.glows) m.emissive.copy(team);
    }
    boardName = name;
    drawBoard();
  };
  setTeam(teamColour, teamName);
  // The board's face may load after the first draw
  void document.fonts?.ready.then(drawBoard);

  return {
    group,
    setTeam,
    dispose: () => {
      for (const d of disposables) d.dispose();
      group.removeFromParent();
    },
  };
}
