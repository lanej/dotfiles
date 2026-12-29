use super::{
    contract::{action::ActionType, *},
    output, Client,
};
use anyhow::Result;

fn terminal(id: u32) -> Option<PaneId> {
    Some(PaneId {
        pane_type: Some(pane_id::PaneType::Terminal(id)),
    })
}

/// Placement is explicit so callers can control focus independently of the target.
#[derive(Default)]
pub struct Placement {
    pub tab_id: Option<u32>,
    pub floating: bool,
    pub direction: Option<Direction>,
    pub near_current_pane: bool,
    pub no_focus: bool,
}

impl Client<'_> {
    fn execute(&self, action: ActionType, query: bool) -> Result<String> {
        let response = self.request(action, query)?;
        // Some runtime versions acknowledge successful mutations with a CLI exit code.
        // A zero exit alone cannot supply query data or a newly created pane ID.
        if !query
            && matches!(&response.message, Some(server_to_client_msg::Message::Exit(exit))
            if exit.exit_reason == ExitReason::CustomExitStatus as i32
                && exit.payload.as_deref() == Some("0"))
        {
            return Ok(String::new());
        }
        output(response)
    }
    pub fn panes(&self, all: bool) -> Result<String> {
        self.execute(
            ActionType::ListPanes(ListPanesAction {
                output_json: true,
                show_all: all,
                ..Default::default()
            }),
            true,
        )
    }
    pub fn tabs(&self, all: bool) -> Result<String> {
        self.execute(
            ActionType::ListTabs(ListTabsAction {
                output_json: true,
                show_all: all,
                ..Default::default()
            }),
            true,
        )
    }
    pub fn clients(&self) -> Result<String> {
        self.execute(ActionType::ListClients(Default::default()), true)
    }
    pub fn focus_from(&self, source: u32, direction: Option<Direction>) -> Result<String> {
        self.execute(
            ActionType::FocusFromPane(FocusFromPaneAction {
                source_pane_id: Some(source),
                direction: direction.map(i32::from),
            }),
            false,
        )
    }
    pub fn focus(&self, id: u32) -> Result<String> {
        self.execute(
            ActionType::FocusPaneByPaneId(FocusPaneByPaneIdAction {
                pane_id: terminal(id),
            }),
            false,
        )
    }
    /// A completed switch can disconnect the requesting CLI client.
    pub fn switch_to(&self, name: &str, terminal: Option<u32>) -> Result<()> {
        let response = self.request(
            ActionType::SwitchSession(SwitchSessionAction {
                name: name.into(),
                pane_id: terminal.map(|pane_id| PaneIdWithPlugin {
                    pane_id,
                    is_plugin: false,
                }),
                ..Default::default()
            }),
            false,
        )?;
        if !matches!(&response.message, Some(server_to_client_msg::Message::Exit(exit))
            if exit.exit_reason == ExitReason::Disconnect as i32)
        {
            output(response)?;
        }
        Ok(())
    }
    pub fn rename(&self, id: u32, name: &str) -> Result<String> {
        self.execute(
            ActionType::RenamePaneByPaneId(RenamePaneByPaneIdAction {
                pane_id: terminal(id),
                name: name.as_bytes().to_vec(),
            }),
            false,
        )
    }
    pub fn floating(&self, tab: u32, visible: bool) -> Result<String> {
        let tab_id = Some(tab);
        self.execute(
            if visible {
                ActionType::ShowFloatingPanes(ShowFloatingPanesAction { tab_id })
            } else {
                ActionType::HideFloatingPanes(HideFloatingPanesAction { tab_id })
            },
            false,
        )
    }
    pub fn write_chars(&self, id: u32, text: &str) -> Result<String> {
        self.execute(
            ActionType::WriteCharsToPaneId(WriteCharsToPaneIdAction {
                pane_id: terminal(id),
                chars: text.into(),
            }),
            false,
        )
    }
    pub fn dump(&self, id: u32, ansi: bool, full: bool) -> Result<String> {
        self.execute(
            ActionType::DumpScreen(DumpScreenAction {
                pane_id: terminal(id),
                ansi,
                include_scrollback: full,
                dump_to_stdout: true,
                ..Default::default()
            }),
            true,
        )
    }
    /// Wait for the new terminal ID, even if a generic acknowledgement arrives first.
    pub fn new_pane(
        &self,
        mut command: RunCommandAction,
        name: String,
        placement: Placement,
    ) -> Result<String> {
        let Placement {
            tab_id,
            floating,
            direction,
            near_current_pane,
            no_focus,
        } = placement;
        let direction = direction.map(i32::from);
        command.direction = direction;
        let command = Some(command);
        let pane_name = Some(name);
        let action = if floating {
            ActionType::NewFloatingPane(NewFloatingPaneAction {
                command,
                pane_name,
                near_current_pane,
                no_focus,
                tab_id,
                ..Default::default()
            })
        } else {
            ActionType::NewTiledPane(NewTiledPaneAction {
                command,
                pane_name,
                near_current_pane,
                no_focus,
                tab_id,
                direction,
                ..Default::default()
            })
        };
        self.execute(action, true)
    }
}
