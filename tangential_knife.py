import inkex
import numpy as np
import os
import tempfile
from inkex.bezier import cspsubdiv, csparea
from inkex import Group, PathElement, Circle

class TangentialKnife(inkex.EffectExtension):
    def add_arguments(self, pars):
        pars.add_argument("--active-tab", type=str, default="")
        
        # Machine
        pars.add_argument("--feed", type=float, default=5000.0)
        pars.add_argument("--angle_tolerance", type=float, default=30.0)
        pars.add_argument("--pneumatic_delay", type=float, default=0.2)
        pars.add_argument("--invert_y", type=inkex.Boolean, default=True)
        
        pars.add_argument("--command_down", type=str, default="M54 P3")
        pars.add_argument("--command_up", type=str, default="M55 P3")
        pars.add_argument("--tool_change", type=str, default="M92")
        pars.add_argument("--axis_letter", type=str, default="C")
        pars.add_argument("--axis_offset", type=float, default=-53.0)
        
        # Fichiers
        pars.add_argument("--directory", type=str, default="")
        pars.add_argument("--filename", type=str, default="output.ngc")

    def get_target_path(self):
        user_dir = self.options.directory.strip()
        user_filename = self.options.filename.strip()
        
        if not user_filename:
            user_filename = "output.ngc"

        if user_dir:
            if not os.path.exists(user_dir):
                try:
                    os.makedirs(user_dir)
                except OSError:
                    inkex.errormsg(f"Erreur : Impossible de créer le dossier :\n{user_dir}")
                    return None
            return os.path.join(user_dir, user_filename)

        input_file = self.options.input_file
        if input_file:
            svg_dir = os.path.dirname(os.path.abspath(input_file))
            temp_root = tempfile.gettempdir()
            if os.path.commonpath([svg_dir, temp_root]) != temp_root:
                return os.path.join(svg_dir, user_filename)

        home_dir = os.path.expanduser("~")
        return os.path.join(home_dir, user_filename)

    def is_path_closed(self, node):
        """ Vérifie si un chemin est fermé géométriquement """
        try:
            csp = node.path.to_superpath()
            # On vérifie chaque sous-chemin, si un seul est ouvert, le path est considéré ouvert
            for subpath in csp:
                start = np.array([subpath[0][1][0], subpath[0][1][1]])
                end = np.array([subpath[-1][1][0], subpath[-1][1][1]])
                if np.linalg.norm(start - end) > 0.1: # Tolérance 0.1mm
                    return False
            return True
        except:
            return False

    def optimize_path_order(self, paths):
        """
        Algorithme de tri Spécial Ski :
        1. Trous / Inserts (Petits fermés) -> Triés par distance
        2. Semelle (Grands fermés) -> Triés par distance
        3. Coupe Rouleau (Ouverts) -> TOUJOURS À LA FIN
        """
        if not paths: return [], 0

        # 1. Analyse initiale
        items = []
        max_area = 0
        open_paths_count = 0

        for node in paths:
            bbox = node.bounding_box()
            area = bbox.area
            center = bbox.center
            
            # Détection fermeture
            closed = self.is_path_closed(node)
            if not closed:
                open_paths_count += 1

            if area > max_area: max_area = area
            
            # Point de départ approximatif pour le tri
            try:
                csp = node.path.to_superpath()
                start_point = (csp[0][0][1][0], csp[0][0][1][1])
            except:
                start_point = (center.x, center.y)

            items.append({
                'node': node,
                'area': area,
                'start': np.array(start_point),
                'closed': closed,
                'is_large': False
            })

        # 2. Catégorisation
        threshold = max_area * 0.6
        
        group_holes = []   # Petits fermés
        group_parts = []   # Grands fermés
        group_cuts = []    # Ouverts (Peu importe la taille)

        for item in items:
            if not item['closed']:
                group_cuts.append(item) # Coupe rouleau
            elif item['area'] >= threshold:
                group_parts.append(item) # Semelle
            else:
                group_holes.append(item) # Inserts

        # 3. Fonction de tri générique (Nearest Neighbor)
        def sort_by_proximity(item_list, start_pos):
            sorted_nodes = []
            current = start_pos
            pool = item_list.copy()
            
            while pool:
                closest_idx = -1
                min_dist = float('inf')
                
                for i, it in enumerate(pool):
                    dist = np.linalg.norm(it['start'] - current)
                    if dist < min_dist:
                        min_dist = dist
                        closest_idx = i
                
                best = pool.pop(closest_idx)
                sorted_nodes.append(best['node'])
                current = best['start']
            
            return sorted_nodes, current

        # 4. Exécution du tri séquentiel
        current_pos = np.array([0.0, 0.0])
        
        final_list = []
        
        # A. D'abord les trous
        sorted_holes, current_pos = sort_by_proximity(group_holes, current_pos)
        final_list.extend(sorted_holes)
        
        # B. Ensuite la semelle
        sorted_parts, current_pos = sort_by_proximity(group_parts, current_pos)
        final_list.extend(sorted_parts)
        
        # C. Enfin la coupe du rouleau (Ouverts)
        sorted_cuts, current_pos = sort_by_proximity(group_cuts, current_pos)
        final_list.extend(sorted_cuts)

        return final_list, open_paths_count

    def effect(self):
        if not self.svg.selection:
            inkex.errormsg("Erreur : Aucun objet sélectionné.")
            return

        final_path = self.get_target_path()
        if final_path is None: return

        self.doc_height = self.svg.viewbox_height
        if self.doc_height is None or self.doc_height == 0:
             self.doc_height = self.svg.unittouu(self.svg.get('height'))

        # --- PREVIEW INIT ---
        self.preview_group = Group()
        self.preview_group.set('inkscape:label', 'Gcode Preview')
        self.preview_group.set('id', 'gcode_preview_layer')
        self.svg.add(self.preview_group)
        
        self.last_x_screen = 0.0
        if self.options.invert_y:
            self.last_y_screen = self.doc_height
        else:
            self.last_y_screen = 0.0

        # --- TRI OPTIMISÉ ---
        raw_paths = list(self.svg.selection.filter(inkex.PathElement))
        paths, open_count = self.optimize_path_order(raw_paths)

        # --- GCODE HEADER ---
        self.gcode = []
        self.gcode.append("(--- HEADER ---)")
        self.gcode.append(f"(Generated by Tangential Knife Plugin)")
        self.gcode.append(f"(File: {os.path.basename(final_path)})")
        self.gcode.append(f"(Origin Bottom-Left: {self.options.invert_y})")
        self.gcode.append(f"(INFO: {open_count} Open Paths detected - scheduled LAST)")
        self.gcode.append("G21 (Units: mm)") 
        self.gcode.append("G90 (Absolute)")
        self.gcode.append(f"{self.options.tool_change} (Tool Change / Init)")
        self.gcode.append(f"F{self.options.feed}")
        self.gcode.append("")

        found_path = False
        object_count = 0
        
        self.gcode.append("(--- MAIN CUTTING LOOP ---)")

        # 4. BOUCLE
        for node in paths:
            found_path = True
            object_count += 1
            
            obj_id = node.get_id()
            self.gcode.append(f"(--- OBJECT {object_count} : ID '{obj_id}' ---)")

            path = node.path.transform(node.composed_transform())

            # Standardize path direction to ensure identical physical dimensions
            if csparea(path.to_superpath()) < 0:
                path = path.reverse()

            csp = path.to_superpath()
            cspsubdiv(csp, 0.01)
            
            for subpath in csp:
                points = [node[1] for node in subpath]
                if len(points) > 1:
                    clean_points = [[float(p[0]), float(p[1])] for p in points]
                    self.process_subpath(np.array(clean_points))
            
            self.gcode.append("")
        
        if not found_path:
            inkex.errormsg("Erreur : Convertissez vos objets en chemins (Ctrl+Shift+C).")
            return

        # 5. FOOTER
        self.gcode.append("(--- FOOTER ---)")
        self.gcode.append(f"{self.options.command_up} (End)")
        self.gcode.append(f"G0 X0 Y0 (Return Home)")
        self.gcode.append("M30 (Stop)")
        
        try:
            with open(final_path, 'w', encoding='utf-8') as f:
                f.write("\n".join(self.gcode))
        except IOError as e:
            inkex.errormsg(f"Erreur d'écriture :\n{str(e)}")

    def add_preview_line(self, x1, y1, x2, y2, type="cut", is_closed=True):
        line = PathElement()
        line.set('d', f"M {x1},{y1} L {x2},{y2}")
        
        if type == "cut":
            if is_closed:
                # BLEU : Chemin Fermé
                line.set('style', 'stroke:#0000FF;stroke-width:0.5;fill:none')
            else:
                # ORANGE : Chemin Ouvert (Fin de coupe)
                line.set('style', 'stroke:#FFA500;stroke-width:1.5;stroke-opacity:0.8;fill:none')
        else:
            # ROUGE : Travel
            line.set('style', 'stroke:#FF0000;stroke-width:0.2;stroke-dasharray:1,1;fill:none')
            
        self.preview_group.add(line)

    def add_orientation_arrow(self, x, y, angle_deg, is_closed=True):
        arrow = PathElement()
        arrow.set('d', "M 0,0 L -3,1.5 L -3,-1.5 Z") 
        
        color = "#00AA00" if is_closed else "#FF8800"
        
        arrow.set('style', f'fill:{color};stroke:none;opacity:0.8')
        arrow.set('transform', f"translate({x},{y}) rotate({angle_deg})")
        self.preview_group.add(arrow)

    def add_lift_marker(self, x, y):
        dot = Circle(cx=str(x), cy=str(y), r="1.0")
        dot.set('style', 'fill:#FF0000;stroke:none;opacity:0.6')
        self.preview_group.add(dot)

    def process_subpath(self, points):
        # DETECTER SI LE CHEMIN EST FERMÉ
        start_pt = points[0]
        end_pt = points[-1]
        dist_closure = np.linalg.norm(start_pt - end_pt)
        is_closed = dist_closure < 0.1

        # 1. PRÉPARATION GCODE
        gcode_points = points.copy()
        if self.options.invert_y:
            gcode_points[:, 1] = self.doc_height - gcode_points[:, 1]

        # 2. CALCUL ANGLES
        deltas = np.diff(gcode_points, axis=0)
        norm = np.linalg.norm(deltas, axis=1)
        valid_indices = norm > 1e-5
        if not np.any(valid_indices): return

        points_filtered = np.vstack([points[0], points[1:][valid_indices]])
        gcode_points_filtered = np.vstack([gcode_points[0], gcode_points[1:][valid_indices]])
        deltas = deltas[valid_indices]
        
        deltas_screen = np.diff(points_filtered, axis=0)
        angles_screen_rad = np.arctan2(deltas_screen[:, 1], deltas_screen[:, 0])
        angles_screen_deg = np.degrees(angles_screen_rad)

        angles_machine_rad = np.arctan2(deltas[:, 1], deltas[:, 0])
        angles_machine_deg = np.degrees(angles_machine_rad)
        angles_machine_deg += self.options.axis_offset

        axis = self.options.axis_letter
        cmd_down = self.options.command_down
        cmd_up = self.options.command_up
        delay = self.options.pneumatic_delay

        start_x_s, start_y_s = points_filtered[0]
        start_x_g, start_y_g = gcode_points_filtered[0]
        start_a = angles_machine_deg[0]
        
        # --- PREVIEW : Travel ---
        self.add_preview_line(self.last_x_screen, self.last_y_screen, start_x_s, start_y_s, "travel")
        
        # --- PREVIEW : Flèche Début ---
        self.add_orientation_arrow(start_x_s, start_y_s, angles_screen_deg[0], is_closed)

        # --- GCODE ---
        self.gcode.append(f"(Start Segment - Closed: {is_closed})")
        self.gcode.append(f"{cmd_up}")
        self.gcode.append(f"G0 X{start_x_g:.3f} Y{start_y_g:.3f} {axis}{start_a:.3f}")
        self.gcode.append(f"{cmd_down}")
        self.gcode.append(f"G4 P{delay}")

        # --- BOUCLE ---
        path_d_preview = f"M {start_x_s},{start_y_s}"

        for i in range(len(angles_machine_deg)):
            xg = gcode_points_filtered[i+1][0]
            yg = gcode_points_filtered[i+1][1]
            xs = points_filtered[i+1][0]
            ys = points_filtered[i+1][1]
            
            a_machine = angles_machine_deg[i]
            a_screen = angles_screen_deg[i]
            
            path_d_preview += f" L {xs},{ys}"
            
            # Corner Logic
            if i > 0:
                prev_a = angles_machine_deg[i-1]
                diff = abs(a_machine - prev_a)
                if diff > 180: diff = 360 - diff
                
                if diff > self.options.angle_tolerance:
                    self.gcode.append(f"(Corner {diff:.1f})")
                    self.gcode.append(cmd_up)
                    self.gcode.append(f"G0 {axis}{a_machine:.3f}")
                    self.gcode.append(cmd_down)
                    self.gcode.append(f"G4 P{delay}")
                    
                    self.add_lift_marker(points_filtered[i][0], points_filtered[i][1])
                    self.add_orientation_arrow(points_filtered[i][0], points_filtered[i][1], a_screen, is_closed)

            self.gcode.append(f"G1 X{xg:.3f} Y{yg:.3f} {axis}{a_machine:.3f}")

        # Dessin Coupe
        poly_cut = PathElement()
        poly_cut.set('d', path_d_preview)
        
        if is_closed:
            style = 'stroke:#0000FF;stroke-width:0.5;fill:none;stroke-linejoin:round;stroke-opacity:0.6'
        else:
            style = 'stroke:#FFA500;stroke-width:1.5;fill:none;stroke-linejoin:round;stroke-opacity:0.8'
            
        poly_cut.set('style', style)
        self.preview_group.add(poly_cut)

        self.last_x_screen = points_filtered[-1][0]
        self.last_y_screen = points_filtered[-1][1]

        self.gcode.append(f"{cmd_up}")
        self.gcode.append(f"G4 P{delay}")

if __name__ == '__main__':
    TangentialKnife().run()