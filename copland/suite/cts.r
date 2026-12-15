#include "Processes.r"
#include "CodeFragments.r"
resource 'cfrg' (0) { { kPowerPCCFragArch, kIsCompleteCFrag, kNoVersionNum, kNoVersionNum,
	kDefaultStackSize, kNoAppSubFolder, kApplicationCFrag, kDataForkCFragLocator, kZeroOffset,
	kCFragGoesToEOF, "CTS" } };
resource 'SIZE' (-1) { reserved, ignoreSuspendResumeEvents, reserved, canBackground,
	needsActivateOnFGSwitch, backgroundAndForeground, dontGetFrontClicks, ignoreChildDiedEvents,
	is32BitCompatible, isHighLevelEventAware, onlyLocalHLEvents, notStationeryAware,
	dontUseTextEditServices, reserved, reserved, reserved, 3072 * 1024, 3072 * 1024 };
