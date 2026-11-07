package istanbul1to3;

import java.lang.reflect.Field;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Viewpoint (first-person 3D) builds a mesh for every non-wall, non-floor sprite from the game's own
 * tile geometry ("game" entry of TileGeometryManager) and ignores the per-mod entries. This copies the
 * tilesets of this mod's common/media/tileGeometry.txt into the "game" entry, so our signs, benches,
 * domes, minarets and statues get 3D shapes in Viewpoint too. Vanilla tilesets are never touched.
 */
public final class Geometry {
    static final String MOD_ID = "Istanbul_1to3";
    static volatile String status = "not run";

    public static synchronized String merge() {
        try {
            Class<?> mgrClass = Class.forName("zombie.tileDepth.TileGeometryManager");
            Object mgr = mgrClass.getMethod("getInstance").invoke(null);
            List<?> mods = (List<?>) field(mgrClass, "modData").get(mgr);
            Object game = null, ours = null;
            for (Object md : mods) {
                String id = (String) field(md.getClass(), "modId").get(md);
                if ("game".equals(id)) game = md;
                if (MOD_ID.equals(id)) ours = md;
            }
            if (game == null || ours == null) {
                return status = "geometry not loaded yet (game=" + (game != null) + ", mod=" + (ours != null) + ")";
            }
            List<Object> gameSets = tilesets(game);
            List<Object> ourSets = tilesets(ours);
            Set<String> have = new HashSet<>();
            for (Object ts : gameSets) have.add(name(ts));
            int added = 0;
            for (Object ts : ourSets) {
                if (have.add(name(ts))) {
                    gameSets.add(ts);
                    added++;
                }
            }
            return status = "merged " + added + " of " + ourSets.size() + " tilesets into game geometry";
        } catch (Throwable t) {
            return status = "merge failed: " + t;
        }
    }

    @SuppressWarnings("unchecked")
    private static List<Object> tilesets(Object modData) throws Exception {
        Object tileGeometry = field(modData.getClass(), "geometry").get(modData);
        Object file = field(tileGeometry.getClass(), "file").get(tileGeometry);
        return (List<Object>) field(file.getClass(), "tilesets").get(file);
    }

    private static String name(Object tileset) throws Exception {
        return (String) field(tileset.getClass(), "name").get(tileset);
    }

    private static Field field(Class<?> c, String n) throws Exception {
        Field f = c.getDeclaredField(n);
        f.setAccessible(true);
        return f;
    }

    private Geometry() {
    }
}
