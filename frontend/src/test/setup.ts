// Test environment shims. jsdom lacks ResizeObserver, which the Glisse Glass
// component needs to measure its panes; browsers provide the real one. The
// stub is inert: observe/unobserve/disconnect do nothing, which is all the
// rendering tests need.

if (typeof globalThis.ResizeObserver === 'undefined') {
  class ResizeObserverStub {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  }
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver =
    ResizeObserverStub;
}
