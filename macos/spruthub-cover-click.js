// Scoped to Sprut.Hub WindowCovering tiles with explicit OPEN/CLOSE/STOP commands.
// Directions are the raw PositionState / C_TargetPositionState enum values.
// State belongs to the individual tile, not the global set of curtains.
function createCoverClickState(lastDirection = null) {
  return { lastDirection, pending: null, stoppedByClick: false };
}
function observeCoverState(memory, state) {
  if (state === 0 || state === 1) {
    memory.lastDirection = state;
    if (memory.pending?.kind === "start") memory.pending = null;
  } else if (state === 2 && memory.pending?.kind === "stop" && memory.pending.sawMovement) {
    memory.pending = null;
  }
}
function coverClick(memory, state, position, inverted, now) {
  if (![0, 1, 2].includes(state) || !Number.isFinite(position)) return null;
  const pending = memory.pending;
  if (pending?.kind === "stop" && now - pending.at < 1500) {
    // Prevent reversal before the motor confirms STOP.
    return null;
  }
  if (pending?.kind === "stop") memory.pending = null;
  if (state !== 2 || (pending?.kind === "start" && now - pending.at < 2000)) {
    if (state !== 2) memory.lastDirection = state;
    memory.stoppedByClick = true;
    memory.pending = { kind: "stop", at: now, sawMovement: state !== 2 };
    return 2;
  }
  memory.pending = null;
  let direction;
  if ((memory.stoppedByClick || (position > 0 && position < 100)) &&
      (memory.lastDirection === 0 || memory.lastDirection === 1)) {
    direction = 1 - memory.lastDirection;
  } else {
    // Match the original tile's initial direction in the configured position coordinate.
    const displayDirection = position === 0 ? 1 : 0;
    direction = inverted ? 1 - displayDirection : displayDirection;
  }
  memory.lastDirection = direction;
  memory.stoppedByClick = false;
  memory.pending = { kind: "start", at: now };
  return direction;
}
