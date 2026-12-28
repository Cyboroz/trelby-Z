from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import trelby.misc as misc


def test_clicking_mcp_url_copies_it_to_system_clipboard(monkeypatch):
    clipboard = Mock()
    clipboard.Open.return_value = True
    clipboard.AddData.return_value = True
    clipboard.Flush.return_value = True
    dc = Mock()
    dc.GetTextExtent.side_effect = lambda text: (
        160 if text.startswith("http") else 60,
        12,
    )
    wx_mock = SimpleNamespace(
        ClientDC=Mock(return_value=dc),
        Rect=Mock(return_value=SimpleNamespace(Contains=Mock(return_value=True))),
        TheClipboard=clipboard,
        TextDataObject=Mock(return_value="clipboard-data"),
    )
    monkeypatch.setattr(misc, "wx", wx_mock)

    status = SimpleNamespace(
        mcpUrl="http://127.0.0.1:8765/sse",
        enterNext="Action",
        tabNext="Character",
        font=object(),
        GetClientSize=Mock(return_value=(400, 24)),
    )
    status._getMcpUrlRect = MethodType(misc.MyStatus._getMcpUrlRect, status)
    event = SimpleNamespace(GetPosition=Mock(return_value=(300, 12)), Skip=Mock())

    misc.MyStatus.OnLeftDown(status, event)

    clipboard.Open.assert_called_once_with()
    clipboard.UsePrimarySelection.assert_called_once_with(False)
    clipboard.Clear.assert_called_once_with()
    clipboard.AddData.assert_called_once_with("clipboard-data")
    clipboard.Flush.assert_called_once_with()
    clipboard.Close.assert_called_once_with()
    wx_mock.TextDataObject.assert_called_once_with(status.mcpUrl)
    event.Skip.assert_not_called()


def test_clicking_outside_mcp_url_does_not_touch_clipboard(monkeypatch):
    clipboard = Mock()
    dc = Mock()
    dc.GetTextExtent.return_value = (160, 12)
    wx_mock = SimpleNamespace(
        ClientDC=Mock(return_value=dc),
        Rect=Mock(return_value=SimpleNamespace(Contains=Mock(return_value=False))),
        TheClipboard=clipboard,
    )
    monkeypatch.setattr(misc, "wx", wx_mock)

    status = SimpleNamespace(
        mcpUrl="http://127.0.0.1:8765/sse",
        enterNext="Action",
        tabNext="Character",
        font=object(),
        GetClientSize=Mock(return_value=(400, 24)),
    )
    status._getMcpUrlRect = MethodType(misc.MyStatus._getMcpUrlRect, status)
    event = SimpleNamespace(GetPosition=Mock(return_value=(20, 12)), Skip=Mock())

    misc.MyStatus.OnLeftDown(status, event)

    clipboard.Open.assert_not_called()
    event.Skip.assert_called_once_with()


def test_mcp_status_reserves_space_for_url_and_page_number(monkeypatch):
    dc = Mock()
    dc.GetTextExtent.side_effect = lambda text: (
        160 if text.startswith("http") else 60,
        12,
    )
    parent = SimpleNamespace(Layout=Mock())
    status = SimpleNamespace(
        mcpUrl="http://127.0.0.1:8765/sse",
        enterNext="Action",
        tabNext="Character",
        font=object(),
        page=2,
        pageCnt=12,
        GetMinSize=Mock(return_value=SimpleNamespace(width=280)),
        SetMinSize=Mock(),
        GetParent=Mock(return_value=parent),
    )
    monkeypatch.setattr(
        misc,
        "wx",
        SimpleNamespace(ClientDC=Mock(return_value=dc)),
    )

    misc.MyStatus._updateMcpStatusWidth(status)

    status.SetMinSize.assert_called_once_with((410, misc.TAB_BAR_HEIGHT))
    parent.Layout.assert_called_once_with()
