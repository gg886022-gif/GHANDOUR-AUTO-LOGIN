APPLICATION_STYLE = """
* {
    font-family: "Segoe UI";
}
QWidget {
    background: #0B0D12;
    color: #F5F3FF;
    font-size: 10pt;
}
QMainWindow {
    background: #0B0D12;
}
QFrame#sidebar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #11101A, stop:1 #171126);
    border-right: 1px solid #29233A;
    min-width: 220px;
    max-width: 220px;
}
QLabel#brand {
    color: #A78BFA;
    font-size: 15pt;
    font-weight: 800;
    letter-spacing: 1px;
}
QLabel#brandMark {
    background: transparent;
}
QLabel#brandSmall {
    color: #F4F1FF;
    font-size: 17pt;
    font-weight: 300;
}
QLabel#pageTitle {
    color: #FFFFFF;
    font-size: 24pt;
    font-weight: 700;
}
QLabel#subtitle, QLabel#muted {
    color: #9C96AD;
}
QLabel#version {
    color: #716A82;
    font-size: 8pt;
}
QLabel#cardTitle {
    color: #9C96AD;
    font-size: 8pt;
    font-weight: 700;
}
QLabel#cardValue {
    color: #FFFFFF;
    font-size: 16pt;
    font-weight: 700;
}
QLabel#sectionTitle {
    color: #CFC9DD;
    font-size: 9pt;
    font-weight: 700;
}
QFrame#card {
    background: #141722;
    border: 1px solid #272A38;
    border-radius: 12px;
}
QPushButton {
    background: #171A24;
    color: #ECE9F7;
    border: 1px solid #292D3D;
    border-radius: 8px;
    padding: 9px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background: #202431;
    border-color: #4A405F;
}
QPushButton#nav {
    text-align: left;
    padding: 11px 12px;
    background: transparent;
    border: 1px solid transparent;
}
QPushButton#nav:hover {
    background: #1E1A2B;
}
QPushButton#nav:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #6D28D9, stop:1 #8B5CF6);
    color: #FFFFFF;
    border: none;
}
QPushButton#navDanger {
    background: transparent;
    color: #F4A6A6;
    border: 1px solid #40272D;
}
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #6D28D9, stop:1 #8B5CF6);
    border: none;
    color: #FFFFFF;
}
QPushButton#primary:hover {
    background: #9F7AEA;
}
QLineEdit, QComboBox {
    background: #131620;
    color: #F5F3FF;
    border: 1px solid #303447;
    border-radius: 8px;
    padding: 8px 10px;
    min-height: 22px;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #8B5CF6;
}
QTableWidget {
    background: #11131B;
    alternate-background-color: #151822;
    gridline-color: #242737;
    border: 1px solid #272A38;
    border-radius: 10px;
    selection-background-color: #39275E;
}
QHeaderView::section {
    background: #171A24;
    color: #AAA4BC;
    border: none;
    border-right: 1px solid #272A38;
    border-bottom: 1px solid #272A38;
    padding: 9px;
    font-weight: 700;
}
QTableWidget::item {
    padding: 8px;
}
QScrollBar:vertical {
    background: #11131B;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #39354A;
    border-radius: 4px;
}
"""
LIGHT_STYLE = APPLICATION_STYLE.replace(
    "#0B0D12", "#F4F5F7"
).replace(
    "#F5F3FF", "#18151F"
).replace(
    "#11101A", "#FFFFFF"
).replace(
    "#171126", "#ECEAF2"
).replace(
    "#141722", "#FFFFFF"
).replace(
    "#11131B", "#FFFFFF"
).replace(
    "#131620", "#F7F7FA"
).replace(
    "#171A24", "#ECEEF4"
).replace(
    "#FFFFFF", "#111827"
)
