package istanbul1to3;

import me.zed_0xff.zombie_buddy.Patch;

/** Re-merge every time the game (re)loads tile geometry. */
@Patch(className = "zombie.tileDepth.TileGeometryManager", methodName = "init", warmUp = true)
public final class InitPatch {
    @Patch.OnExit(suppress = Throwable.class)
    public static void exit() {
        System.out.println("[Istanbul_1to3] " + Geometry.merge());
    }

    private InitPatch() {
    }
}
