part = "plate";

$fn = 64;

neck_R      = 60;
wall        = 2.4;
floor_t     = 2.0;
lid_t       = 2.4;
corner_r    = 4;
boss_d      = 5.6;
boss_ext    = 2.4;
gap         = 1.0;
top_clear   = 0.6;
fit_clear   = 1.0;
edge_c      = 1.2;

screw_hole_d  = 1.7;
screw_clear_d = 2.4;
cb_d          = 4.2;
cb_h          = 1.3;

lug_en  = true;
strap_w = 20;
lug_len = 9;
lug_t   = 3;
slot_w  = 3.5;

D           = 30;
lis_dy      = 20;
cone_top_d  = 20;
cone_bot_d  = 6;
cone_d      = 4;
head_floor  = 1.2;
port_d      = 3;

pcb_x       = 14.5;
pcb_y       = 15.0;
pcb_t       = 1.6;
gasket_t    = 0.5;
pcb_tol     = 0.3;
pocket_d    = pcb_t + gasket_t;

lis_x       = 16;
lis_y       = 12.5;
lis_t       = 1.6;
lis_pocket_d = lis_t + 0.5;

ring_cs     = 1.5;
ring_id     = 22;
groove_w    = ring_cs + 0.3;
groove_d    = 0.9;
ring_rc     = ring_id/2 + ring_cs/2;

head_screw_depth = 5;
head_cap_t       = 3.5;
head_cap_recess  = 2;
tie_y            = lis_dy + 9.5;

H = cone_d + head_floor + max(pocket_d, lis_pocket_d);
head_pocket_h = H - cone_d - head_floor;

head_screws = [[-9, -9], [9, -9], [-11.5, lis_dy/2], [11.5, lis_dy/2],
               [-10, lis_dy + 8.5], [10, lis_dy + 8.5]];

esp_dim  = [25.4, 69.6, 5.0];
sd_dim   = [24.0, 42.0, 4.0];
tp_dim   = [17.0, 26.0, 4.5];
mt_dim   = [17.5, 37.0, 6.0];
rtc_dim  = [22.0, 38.0, 9.0];
batt_dim = [50.0, 60.0, 6.5];
usb_w       = 20;
sd_slot_w   = 16;
sd_slot_h   = 3.2;
sd_slot_z   = 0.8;
btn_d       = 6.2;
led_d       = 3.2;
sw_cut      = [9.2, 4.2];

chest_lid_t = 3.5;
col3_w      = max(mt_dim[0], rtc_dim[0]);
chest_w = esp_dim[0] + sd_dim[0] + col3_w + 2*gap + fit_clear;
chest_l = max(esp_dim[1], max(sd_dim[1] + gap + tp_dim[1], mt_dim[1] + gap + rtc_dim[1]))
          + fit_clear + 2*boss_ext;
chest_h = batt_dim[2] + gap + max(esp_dim[2], max(sd_dim[2], max(tp_dim[2], max(mt_dim[2], rtc_dim[2]))))
          + top_clear;
chest_ci = [chest_w, chest_l, chest_h];

x0   = -chest_w/2 + fit_clear/2;
esp_x = x0 + esp_dim[0]/2;
sd_x  = x0 + esp_dim[0] + gap + sd_dim[0]/2;

pod_batt_dim = [34, 50, 5.5];
logic_ci = [max(esp_dim[0], sd_dim[0]) + fit_clear,
            max(esp_dim[1], sd_dim[1]) + fit_clear + 2*boss_ext,
            sd_dim[2] + gap + esp_dim[2] + top_clear];
power_ci = [max(pod_batt_dim[0], tp_dim[0] + gap + mt_dim[0]) + fit_clear,
            max(pod_batt_dim[1], max(tp_dim[1], mt_dim[1])) + fit_clear + 2*boss_ext,
            pod_batt_dim[2] + gap + max(tp_dim[2], mt_dim[2]) + top_clear];
sw_pos = [0, -18];

function sag(w, R) = R > 0 ? R - sqrt(R*R - w*w/4) : 0;

function boss_pos(ci) = [for (sx = [-1, 1]) for (sy = [-1, 1]) [sx*ci[0]/2, sy*ci[1]/2]];

module rbox(w, l, h, r) {
    hull() for (sx = [-1, 1], sy = [-1, 1])
        translate([sx*(w/2 - r), sy*(l/2 - r), 0]) cylinder(r = r, h = h);
}

module pod_outer(w, l, h, R) {
    s = sag(w, R);
    if (R > 0)
        difference() {
            translate([0, 0, -s - 0.5]) rbox(w, l, h + s + 0.5, corner_r);
            translate([0, 0, -R]) rotate([90, 0, 0])
                cylinder(r = R, h = l + 20, center = true, $fn = 180);
        }
    else
        rbox(w, l, h, corner_r);
}

module pod_tray(ci, R = neck_R) {
    ow = ci[0] + 2*wall;
    ol = ci[1] + 2*wall;
    h  = floor_t + ci[2];
    s  = sag(ow, R);
    difference() {
        union() {
            pod_outer(ow, ol, h, R);
            if (lug_en)
                for (sx = [-1, 1])
                    translate([sx*(ow/2 + lug_len/2 - 1.5), 0, -s + lug_t/2])
                        cube([lug_len + 3, strap_w + 8, lug_t], center = true);
        }
        difference() {
            translate([0, 0, floor_t]) rbox(ci[0], ci[1], ci[2] + 1, 1);
            for (p = boss_pos(ci))
                translate([p[0], p[1], floor_t - 0.01]) cylinder(d = boss_d, h = ci[2] + 2);
        }
        for (p = boss_pos(ci))
            translate([p[0], p[1], floor_t + 1]) cylinder(d = screw_hole_d, h = ci[2] + 1);
        for (sx = [-1, 1])
            translate([sx*(ci[0]/2 + wall/2), 0, h - 1]) cube([wall + 1, 10, 4], center = true);
        if (lug_en)
            for (sx = [-1, 1])
                translate([sx*(ow/2 + lug_len/2), 0, -s + lug_t/2])
                    cube([slot_w, strap_w, lug_t + 0.02], center = true);
        children();
    }
}

module pod_lid(ci, t = lid_t) {
    ow = ci[0] + 2*wall;
    ol = ci[1] + 2*wall;
    difference() {
        rbox(ow, ol, t, corner_r);
        for (p = boss_pos(ci)) {
            translate([p[0], p[1], -0.01]) cylinder(d = screw_clear_d, h = t + 0.02);
            translate([p[0], p[1], -0.01]) cylinder(d = cb_d, h = cb_h);
        }
        children();
    }
}

module chest_box() {
    ci = chest_ci;
    assert(batt_dim[0] <= ci[0] && batt_dim[1] <= ci[1], "battery footprint does not fit the box");
    z_top = floor_t + batt_dim[2] + gap;
    pod_tray(ci, 0) {
        translate([esp_x - usb_w/2, ci[1]/2 - 1, z_top + 1.2]) cube([usb_w, wall + 2, 4.1]);
        translate([sd_x - 5, ci[1]/2 - 1, z_top + 1.0]) cube([10, wall + 2, 4.2]);
        translate([sd_x - sd_slot_w/2, -ci[1]/2 - wall - 1, z_top + sd_slot_z])
            cube([sd_slot_w, wall + 2, sd_slot_h]);
    }
}

module btn_hole() {
    translate([0, 0, -0.01]) cylinder(d = btn_d, h = chest_lid_t + 0.02);
    translate([0, 0, -0.01]) cylinder(d = 14, h = 1.5);
}

module chest_lid() {
    ci = chest_ci;
    sd_yc = -ci[1]/2 + boss_ext + fit_clear/2 + sd_dim[1]/2;
    tp_yc =  ci[1]/2 - boss_ext - fit_clear/2 - tp_dim[1]/2;
    pod_lid(ci, chest_lid_t) {
        translate([sd_x - 8, sd_yc, 0]) btn_hole();
        translate([sd_x + 8, sd_yc, 0]) btn_hole();
        translate([sd_x, sd_yc + 14, -0.01]) cylinder(d = led_d, h = chest_lid_t + 0.02);
        translate([sd_x, tp_yc, -0.01]) translate([-sw_cut[0]/2, -sw_cut[1]/2, 0])
            cube([sw_cut[0], sw_cut[1], chest_lid_t + 0.02]);
    }
}

module logic_pod() {
    ci = logic_ci;
    z_esp = floor_t + sd_dim[2] + gap;
    pod_tray(ci) {
        translate([-usb_w/2, ci[1]/2 - 1, z_esp + 1.2]) cube([usb_w, wall + 2, 4.1]);
        translate([-sd_slot_w/2, -ci[1]/2 - wall - 1, floor_t + sd_slot_z])
            cube([sd_slot_w, wall + 2, sd_slot_h]);
    }
}
module logic_lid() {
    pod_lid(logic_ci) {
        translate([-6, 0, -1]) cylinder(d = btn_d, h = lid_t + 2);
        translate([ 6, 0, -1]) cylinder(d = btn_d, h = lid_t + 2);
        translate([ 0, 14, -1]) cylinder(d = led_d, h = lid_t + 2);
    }
}
module power_pod() {
    ci = power_ci;
    z_top = floor_t + pod_batt_dim[2] + gap;
    tp_x  = -ci[0]/2 + fit_clear/2 + tp_dim[0]/2;
    pod_tray(ci) {
        translate([tp_x - 5, ci[1]/2 - 1, z_top + 1.0]) cube([10, wall + 2, 4.2]);
    }
}
module power_lid() {
    pod_lid(power_ci) {
        translate([sw_pos[0], sw_pos[1], -1])
            translate([-sw_cut[0]/2, -sw_cut[1]/2, 0]) cube([sw_cut[0], sw_cut[1], lid_t + 2]);
    }
}

module head_shape() {
    hull() {
        circle(d = D);
        translate([0, lis_dy]) circle(d = D);
    }
}

module chamfer_extrude(h) {
    hull() {
        linear_extrude(0.01) offset(delta = -edge_c) head_shape();
        translate([0, 0, edge_c]) linear_extrude(h - edge_c) head_shape();
    }
}

module head() {
    difference() {
        union() {
            chamfer_extrude(H);
            if (lug_en)
                for (s = [-1, 1])
                    translate([s*(D/2 + lug_len/2 - 1.5), lis_dy/2, lug_t/2])
                        cube([lug_len + 3, strap_w + 8, lug_t], center = true);
        }
        translate([0, 0, -0.01]) cylinder(h = cone_d + 0.02, d1 = cone_top_d, d2 = cone_bot_d);
        translate([0, 0, cone_d - 0.1]) cylinder(d = port_d, h = head_floor + head_pocket_h + 1);
        translate([0, 0, -0.01]) rotate_extrude()
            translate([ring_rc - groove_w/2, 0]) square([groove_w, groove_d + 0.01]);
        translate([-(pcb_x + pcb_tol)/2, -(pcb_y + pcb_tol)/2, cone_d + head_floor])
            cube([pcb_x + pcb_tol, pcb_y + pcb_tol, head_pocket_h + 0.01]);
        translate([-(lis_x + pcb_tol)/2, lis_dy - (lis_y + pcb_tol)/2, cone_d + head_floor])
            cube([lis_x + pcb_tol, lis_y + pcb_tol, head_pocket_h + 0.01]);
        for (p = head_screws)
            translate([p[0], p[1], H - head_screw_depth]) cylinder(d = screw_hole_d, h = head_screw_depth + 0.01);
        if (lug_en)
            for (s = [-1, 1])
                translate([s*(D/2 + lug_len/2), lis_dy/2, lug_t/2])
                    cube([slot_w, strap_w, lug_t + 0.02], center = true);
    }
}

module head_cap() {
    z0 = head_cap_t - head_cap_recess;
    difference() {
        chamfer_extrude(head_cap_t);
        translate([-(pcb_x - 1.5)/2, -(pcb_y - 1.5)/2, z0])
            cube([pcb_x - 1.5, pcb_y - 1.5, head_cap_recess + 0.01]);
        translate([-(lis_x - 1.5)/2, lis_dy - (lis_y - 1.5)/2, z0])
            cube([lis_x - 1.5, lis_y - 1.5, head_cap_recess + 0.01]);
        translate([-3.5, 0, z0]) cube([7, lis_dy + D/2 + 1, head_cap_recess + 0.01]);
        translate([-6.8, tie_y - 1.6, z0]) cube([13.6, 3.2, head_cap_recess + 0.01]);
        for (sx = [-1, 1])
            translate([sx*5.4 - 0.9, tie_y - 1.6, -0.01]) cube([1.8, 3.2, head_cap_t + 0.02]);
        for (p = head_screws) {
            translate([p[0], p[1], -0.01]) cylinder(d = screw_clear_d, h = head_cap_t + 0.02);
            translate([p[0], p[1], -0.01]) cylinder(d = cb_d, h = cb_h);
        }
    }
}

module ring() {
    rotate_extrude() translate([ring_rc, ring_cs/2]) circle(d = ring_cs, $fn = 32);
}

module plate() {
    head();
    translate([62, 0, 0]) head_cap();
    translate([0, -110, 0]) chest_box();
    translate([110, -110, 0]) chest_lid();
}

module plate_1b() {
    head();
    translate([62, 0, 0]) head_cap();
    translate([0, -75, 0]) logic_pod();
    translate([62, -75, 0]) logic_lid();
    translate([130, -75, 0]) power_pod();
    translate([125, 0, 0]) power_lid();
}

if (part == "head") head();
else if (part == "head_cap") head_cap();
else if (part == "chest_box") chest_box();
else if (part == "chest_lid") chest_lid();
else if (part == "power_pod") power_pod();
else if (part == "power_lid") power_lid();
else if (part == "logic_pod") logic_pod();
else if (part == "logic_lid") logic_lid();
else if (part == "ring") ring();
else if (part == "plate_1b") plate_1b();
else plate();
