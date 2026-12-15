#include "Dialogs.r"
#include "MacTypes.r"

#define CFRAG_NAME "TCP/IP Setup"

resource 'DLOG' (128, purgeable) {
    {60, 60, 290, 410}, movableDBoxProc, invisible, noGoAway, 0, 128,
    "TCP/IP", centerMainScreen
};

resource 'DITL' (128, purgeable) {
    {
        {196, 256, 216, 336}, Button { enabled, "Save" };
        {196, 162, 216, 242}, Button { enabled, "Cancel" };
        { 18,  14,  34, 140}, StaticText { disabled, "IP address:" };
        { 18, 150,  34, 330}, EditText { enabled, "" };
        { 48,  14,  64, 140}, StaticText { disabled, "Subnet mask:" };
        { 48, 150,  64, 330}, EditText { enabled, "" };
        { 78,  14,  94, 140}, StaticText { disabled, "Router address:" };
        { 78, 150,  94, 330}, EditText { enabled, "" };
        {108,  14, 124, 140}, StaticText { disabled, "Name server:" };
        {108, 150, 124, 330}, EditText { enabled, "" };
        {136,  14, 152, 336}, StaticText { disabled, "Restart for changes to take effect." };
        {158,  14, 190, 336}, StaticText { disabled, "" }
    }
};

resource 'vers' (1) {
    0x01, 0x00, release, 0x00, verUS, "1.0",
    "1.0, TCP/IP settings for Copland"
};
