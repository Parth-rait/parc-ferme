// Shared world layout. 1 unit = 1 cm. x forward along the car, y to its left, z up.
// The belts' top face is z = 0. "Sprung" parts move down with the body's heave; "unsprung" parts do not.

export const PLATE = { x: -292, y: -132, w: 592, d: 264, r: 12 };
export const PLATE_TOP = -2;
export const PLATE_H = 12;
export const FOOT_H = 5;

export const AXLE = { f: { x: 170, r: 35.5, w: 28 }, r: { x: -170, r: 36, w: 37 } };
export const TRACK_Y = 78; // wheel centre, either side

export const HEAVE_MAX = 4; // drawn units of body drop at full compression, see model.heaveDrawn
export const BODY_X = [-247, 262]; // rear wing to front wing

// The mean wheel travel in mm that draws as HEAVE_MAX.
export const HEAVE_MM = 24;
