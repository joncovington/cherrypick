/**
 * What is open over the page, in the order it opened: modal dialogs (`useModalDialog`) and popovers
 * (`usePopover`). Two questions, two answers:
 *
 * - Esc goes to the top layer of either kind, so it closes one thing: the columns menu inside the
 *   filter panel, not the panel with it.
 * - Tab stays inside the top modal. A popover doesn't trap Tab, and one open inside a modal leaves
 *   the modal's trap in force.
 *
 * Pure on purpose, like `dialogFocus.ts`: generic over what a layer is, so it is tested without a DOM.
 */
export class LayerStack<T> {
  private layers: { el: T; modal: boolean }[] = [];

  push(el: T, modal: boolean): void {
    this.layers.push({ el, modal });
  }

  /** Takes out the latest entry for `el`; a layer closing out of order leaves the rest in place. */
  remove(el: T): void {
    for (let i = this.layers.length - 1; i >= 0; i--) {
      if (this.layers[i]!.el === el) {
        this.layers.splice(i, 1);
        return;
      }
    }
  }

  /** The layer Esc goes to. */
  top(): T | undefined {
    return this.layers[this.layers.length - 1]?.el;
  }

  /** The modal Tab stays inside. */
  topModal(): T | undefined {
    for (let i = this.layers.length - 1; i >= 0; i--) if (this.layers[i]!.modal) return this.layers[i]!.el;
    return undefined;
  }
}
