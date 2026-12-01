/**
 * Browser half of dsh-roadmap-kit.
 *
 * It does exactly one thing: the composer gets a button that opens the roadmap
 * board as a right-Sidebar Browser tab. The board is roadmap/serve.py, which the
 * Host half starts, and the Harness already ships a Browser tab type that renders
 * HTTP(S) pages including loopback services — reimplementing that tab (an iframe,
 * its history, its chrome) would only add a worse copy.
 *
 * Deliberately minimal, following the decoration template: one slot registration,
 * one documented navigation call. Every seat failure is reported to the console
 * and the context logger instead of throwing.
 */
window.__ModuleLoader__.load({
  id: 'dsh-roadmap-kit',
  factory(require) {
    const React = require('react')
    const h = React.createElement

    /** This package's identity: the module id and the slot registration id. */
    const PACKAGE = 'dsh-roadmap-kit'
    /** The board the Host half starts, and the built-in tab kind that shows it. */
    const BOARD_URL = 'http://127.0.0.1:1422/'
    const BROWSER_KIND = 'browser'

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

    /** Set by apply once the sidebar controller is available. */
    let openBoard = () => {}

    /** The composer-dock button that opens the board tab. */
    function BoardButton() {
      return h('button', {
        type: 'button',
        title: 'Open the roadmap board in the sidebar',
        style: buttonStyle,
        onClick: () => openBoard(),
      }, 'Roadmap')
    }

    try {
      console.info('[dsh-roadmap-kit] client module materialized')
    } catch {
      // A console that refuses the call is not a reason to fail the module.
    }

    return {
      inject: ['slots'],

      /**
       * Register the opener.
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
            // Same here.
          }
        }

        try {
          ctx.inject(['sidebarRight'], (scoped) => {
            openBoard = () => {
              try {
                scoped.sidebarRight.openTab(BROWSER_KIND, { params: { url: BOARD_URL } })
              } catch (error) {
                warn('could not open the board tab', error)
              }
            }
          })
        } catch (error) {
          warn('no right sidebar in this build', error)
        }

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
