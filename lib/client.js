/**
 * Browser half of dsh-roadmap-kit.
 *
 * The board already exists, with its own drag, gating and write token, in
 * roadmap/serve.py. This module adds a right-sidebar tab that frames that page
 * instead of reimplementing it in React, plus one small button under the
 * composer so the tab is reachable without a guide entry.
 *
 * Loaded by the Harness module table, which supplies React; it is a classic
 * browser script, not an ES module, so it must follow the loader contract.
 *
 * Every seat registers defensively: a Harness build without one of these slots
 * loses one entry point, not the whole module.
 */
window.__ModuleLoader__.load({
  id: 'dsh-roadmap-kit',
  factory(require) {
    const React = require('react')
    const h = React.createElement

    /** This package's identity, used as the tab type id and the body key. */
    const PACKAGE = 'dsh-roadmap-kit'
    /** Page kind of the roadmap tab. */
    const TAB_KIND = PACKAGE
    /** Must match the port the Host plugin starts roadmap/serve.py on. */
    const BOARD_URL = 'http://127.0.0.1:1422/'

    const frameStyle = { display: 'flex', flex: '1 1 auto', minHeight: 0, width: '100%', height: '100%' }
    const iframeStyle = { flex: '1 1 auto', width: '100%', height: '100%', border: '0', background: '#fff' }
    const buttonStyle = {
      alignSelf: 'center',
      padding: '2px 10px',
      borderRadius: 999,
      border: '1px solid color-mix(in srgb, currentColor 25%, transparent)',
      background: 'transparent',
      color: 'inherit',
      font: 'inherit',
      fontSize: 12,
      cursor: 'pointer',
    }

    /** Opened lazily by `apply`; a Harness without the sidebar keeps the no-op. */
    let openBoard = () => {}

    /** The tab body: the board page, filling the pane. */
    function BoardPanel() {
      return h('div', { style: frameStyle },
        h('iframe', { src: BOARD_URL, title: 'Roadmap board', style: iframeStyle }))
    }

    /** The composer-dock button that opens the tab. */
    function BoardButton() {
      return h('button', {
        type: 'button',
        title: 'Open the roadmap board',
        style: buttonStyle,
        onClick: () => openBoard(),
      }, 'Roadmap')
    }

    // One line per page load: the fastest way to tell "the module never ran"
    // apart from "it ran and a seat rejected it".
    try {
      console.info('[dsh-roadmap-kit] client module materialized; opening the board tab via', BOARD_URL)
    } catch {
      // A console that refuses the call is not a reason to fail the module.
    }

    return {
      inject: ['slots'],

      /**
       * Register the tab type, its body and the opener.
       * @param {object} ctx - Client context with `slots` injected.
       */
      apply(ctx) {
        const warn = (message, error) => {
          const line = `dsh-roadmap-kit: ${message}: ${error?.message ?? error}`
          try {
            ctx.logger?.warn?.(line)
          } catch {
            // Logging must never be the thing that breaks the page.
          }
          try {
            console.warn(`[dsh-roadmap-kit] ${line}`)
          } catch {
            // Same here: the console is a convenience, not a dependency.
          }
        }

        // The navigation controller tells the button how to open the tab.
        try {
          ctx.inject(['sidebarRight'], (scoped) => {
            openBoard = () => {
              try {
                scoped.sidebarRight.openTab(TAB_KIND)
              } catch (error) {
                warn('could not open the board tab', error)
              }
            }
          })
        } catch (error) {
          warn('no right sidebar in this build', error)
        }

        // The tab type: a page type with a guide entry, so the "+" control lists it.
        try {
          ctx.inject(['sidebarRightTabs'], (scoped) => {
            const dispose = scoped.sidebarRightTabs.register({
              id: PACKAGE,
              kind: TAB_KIND,
              title: () => 'Roadmap',
            })
            return () => {
              try {
                dispose?.()
              } catch {
                // Withdrawal after teardown is not an error worth reporting.
              }
            }
          })
        } catch (error) {
          warn('no tab registry in this build', error)
        }

        // The tab body.
        try {
          ctx.slots.inject('sidebar.right.pane.tab', () => ctx.slots.register({
            name: 'sidebar.right.pane.tab',
            key: PACKAGE,
          }, BoardPanel))
        } catch (error) {
          warn('no tab pane slot in this build', error)
        }

        // The opener under the composer.
        try {
          ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
            name: 'conversation.composer.dock',
            id: `${PACKAGE}.open`,
            order: 20,
          }, BoardButton))
        } catch (error) {
          warn('no composer dock in this build', error)
        }
      },
    }
  },
})
