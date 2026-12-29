use super::{
    contract::{action::ActionType as A, *},
    output, Client,
};
use anyhow::Result;

fn terminal(id: u32) -> Option<PaneId> {
    Some(PaneId {
        pane_type: Some(pane_id::PaneType::Terminal(id)),
    })
}

impl Client<'_> {
    fn execute(&self, action: A, query: bool) -> Result<String> {
        output(self.request(action, query)?)
    }
    pub fn panes(&self, all: bool) -> Result<String> {
        self.execute(
            A::ListPanes(ListPanesAction {
                output_json: true,
                show_all: all,
                ..Default::default()
            }),
            true,
        )
    }
    pub fn tabs(&self, all: bool) -> Result<String> {
        self.execute(
            A::ListTabs(ListTabsAction {
                output_json: true,
                show_all: all,
                ..Default::default()
            }),
            true,
        )
    }
    pub fn clients(&self) -> Result<String> {
        self.execute(A::ListClients(Default::default()), true)
    }
    pub fn focus_from(&self, source: u32, direction: Option<Direction>) -> Result<String> {
        self.execute(
            A::FocusFromPane(FocusFromPaneAction {
                source_pane_id: Some(source),
                direction: direction.map(i32::from),
            }),
            false,
        )
    }
    pub fn focus(&self, id: u32) -> Result<String> {
        self.execute(
            A::FocusPaneByPaneId(FocusPaneByPaneIdAction {
                pane_id: terminal(id),
            }),
            false,
        )
    }
    pub fn switch_to(&self, name: &str, id: u32) -> Result<String> {
        self.execute(
            A::SwitchSession(SwitchSessionAction {
                name: name.into(),
                pane_id: Some(PaneIdWithPlugin {
                    pane_id: id,
                    is_plugin: false,
                }),
                ..Default::default()
            }),
            false,
        )
    }
    pub fn rename(&self, id: u32, name: &str) -> Result<String> {
        self.execute(
            A::RenamePaneByPaneId(RenamePaneByPaneIdAction {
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
                A::ShowFloatingPanes(ShowFloatingPanesAction { tab_id })
            } else {
                A::HideFloatingPanes(HideFloatingPanesAction { tab_id })
            },
            false,
        )
    }
    pub fn write_chars(&self, id: u32, text: &str) -> Result<String> {
        self.execute(
            A::WriteCharsToPaneId(WriteCharsToPaneIdAction {
                pane_id: terminal(id),
                chars: text.into(),
            }),
            false,
        )
    }
    pub fn dump(&self, id: u32, ansi: bool, full: bool) -> Result<String> {
        self.execute(
            A::DumpScreen(DumpScreenAction {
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
        command: RunCommandAction,
        name: String,
        tab: Option<u32>,
        floating: bool,
    ) -> Result<String> {
        let command = Some(command);
        let pane_name = Some(name);
        let near_current_pane = tab.is_none();
        let no_focus = tab.is_some();
        let action = if floating {
            A::NewFloatingPane(NewFloatingPaneAction {
                command,
                pane_name,
                near_current_pane,
                no_focus,
                tab_id: tab,
                ..Default::default()
            })
        } else {
            A::NewTiledPane(NewTiledPaneAction {
                command,
                pane_name,
                near_current_pane,
                no_focus,
                tab_id: tab,
                direction: near_current_pane.then_some(Direction::Right as i32),
                ..Default::default()
            })
        };
        self.execute(action, true)
    }
}
