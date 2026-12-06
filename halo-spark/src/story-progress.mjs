export function calculateStoryProgress(scrollY, totalScroll, endFraction = 0.67) {
  const finalScroll = Math.max(1, totalScroll * endFraction);
  return Math.min(1, Math.max(0, scrollY / finalScroll));
}
