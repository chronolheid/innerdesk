/* Апплет lxpanel: рисует число, которое в файл пишет кто-то другой. Так на панели видно то, чего гость сам не знает: нагрузку настоящей видеокарты, кадры хозяина.
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Plugin {
 *     type=gauge
 *     Config { File=gauge/gpu  Label=GPU  Color=#76B900  Width=76  Command=lxtask }
 * }
 * File: путь от XDG_RUNTIME_DIR, три строки: доля от 0 до 1, надпись, подсказка. Дольше 5 секунд не обновляли: число больше не показываем.
 */
#include <glib/gstdio.h>
#include <lxpanel/plugin.h>
#include <string.h>
#include <time.h>

#define MOST 512

typedef struct {
    GtkWidget *area;
    char *file, *label, *command, *text;
    GdkRGBA color;
    float past[MOST];
    unsigned int at, timer;
} Gauge;

static gboolean tick(gpointer data)
{
    Gauge *g = data;
    GStatBuf info;
    char *all = NULL;
    double fill = 0;
    const char *text = "—", *tip = "";
    char **lines = NULL;

    if (g_stat(g->file, &info) == 0 && time(NULL) - info.st_mtime < 5 && g_file_get_contents(g->file, &all, NULL, NULL) && g_utf8_validate(all, -1, NULL)) {
        lines = g_strsplit(all, "\n", 3);
        if (g_strv_length(lines) == 3) {
            fill = CLAMP(g_ascii_strtod(lines[0], NULL), 0, 1);
            text = lines[1];
            tip = g_strstrip(lines[2]);
        }
    }
    g->past[g->at] = fill == fill ? fill : 0;
    g->at = (g->at + 1) % MOST;
    g_free(g->text);
    g->text = *g->label ? g_strdup_printf("%s %s", g->label, text) : g_strdup(text);
    gtk_widget_set_tooltip_text(g->area, *tip ? tip : g->text);
    gtk_widget_queue_draw(g->area);
    g_strfreev(lines);
    g_free(all);
    return TRUE;
}

static gboolean draw(GtkWidget *widget, cairo_t *cr, gpointer data)
{
    Gauge *g = data;
    int w = gtk_widget_get_allocated_width(widget), h = gtk_widget_get_allocated_height(widget), i, tw, th;
    PangoLayout *line;
    PangoFontDescription *font;

    cairo_set_source_rgb(cr, .04, .05, .06);
    cairo_rectangle(cr, 1, 2, w - 2, h - 4);
    cairo_fill(cr);
    cairo_set_source_rgba(cr, g->color.red, g->color.green, g->color.blue, .55);
    for (i = 0; i < w - 2 && i < MOST; i++) {
        double high = g->past[(g->at + MOST - 1 - i) % MOST] * (h - 4);
        cairo_rectangle(cr, w - 2 - i, h - 2 - high, 1, high);
    }
    cairo_fill(cr);

    line = gtk_widget_create_pango_layout(widget, g->text);
    font = pango_font_description_from_string("DejaVu Sans Bold 8");
    pango_layout_set_font_description(line, font);
    pango_font_description_free(font);
    pango_layout_get_pixel_size(line, &tw, &th);
    cairo_move_to(cr, (w - tw) / 2 + 1, (h - th) / 2 + 1);
    cairo_set_source_rgb(cr, 0, 0, 0);
    pango_cairo_show_layout(cr, line);
    cairo_move_to(cr, (w - tw) / 2, (h - th) / 2);
    cairo_set_source_rgb(cr, 1, 1, 1);
    pango_cairo_show_layout(cr, line);
    g_object_unref(line);
    return FALSE;
}

static gboolean press(GtkWidget *widget, GdkEventButton *e, LXPanel *panel)
{
    Gauge *g = lxpanel_plugin_get_data(widget);
    if (e->button != 1 || !*g->command)
        return FALSE; /* правая кнопка: обычное меню панели */
    g_spawn_command_line_async(g->command, NULL);
    return TRUE;
}

static void gone(gpointer data)
{
    Gauge *g = data;
    g_source_remove(g->timer);
    g_free(g->file);
    g_free(g->label);
    g_free(g->command);
    g_free(g->text);
    g_free(g);
}

static char *word(config_setting_t *s, const char *name, const char *other)
{
    const char *v = NULL;
    return g_strdup(config_setting_lookup_string(s, name, &v) && v ? v : other);
}

static GtkWidget *born(LXPanel *panel, config_setting_t *settings)
{
    Gauge *g = g_new0(Gauge, 1);
    GtkWidget *box = gtk_event_box_new();
    int width = 76;
    char *file = word(settings, "File", "gauge/gauge"), *color = word(settings, "Color", "#4A90D9");

    gtk_widget_set_has_window(box, FALSE);
    lxpanel_plugin_set_data(box, g, gone);
    config_setting_lookup_int(settings, "Width", &width);
    g->file = g_build_filename(g_get_user_runtime_dir(), file, NULL);
    g->label = word(settings, "Label", "");
    g->command = word(settings, "Command", "");
    if (!gdk_rgba_parse(&g->color, color))
        gdk_rgba_parse(&g->color, "#4A90D9");
    g_free(file);
    g_free(color);

    g->area = gtk_drawing_area_new();
    gtk_widget_add_events(g->area, GDK_BUTTON_PRESS_MASK);
    gtk_widget_set_size_request(g->area, CLAMP(width, 16, MOST), 26);
    gtk_container_add(GTK_CONTAINER(box), g->area);
    g_signal_connect(g->area, "draw", G_CALLBACK(draw), g);
    tick(g);
    gtk_widget_show(g->area);
    g->timer = g_timeout_add(1000, tick, g);
    return box;
}

FM_DEFINE_MODULE(lxpanel_gtk, gauge)

LXPanelPluginInit fm_module_init_lxpanel_gtk = {
    .name = "Gauge",
    .description = "A number from the host",
    .new_instance = born,
    .button_press_event = press,
};
