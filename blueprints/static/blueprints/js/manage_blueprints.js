/* global blueprintsSettings */

$(document).ready(function () {
    "use strict";

    var listUserOwnerUrl = blueprintsSettings.listUserOwnerUrl;
    function removeOwnerUrl(id) {
        return blueprintsSettings.removeOwnerUrl.replace("12345", id);
    }
    var dataTablesPageLength = blueprintsSettings.dataTablesPageLength;
    var dataTablesPaging = blueprintsSettings.dataTablesPaging;
    var removeBlueprintsText = blueprintsSettings.translation.removeBlueprints;

    /* show the owner of the clicked button in the modal */
    $("#modalRemoveOwner").on("show.bs.modal", function (event) {
        const button = $(event.relatedTarget);
        $("#formRemoveOwner").attr("action", button.attr("data-url"));
        $("#removeOwnerName").text(button.attr("data-name"));
    });

    /* dataTable def */
    $("#table-manage-blueprints").DataTable({
        ajax: {
            url: listUserOwnerUrl,
            dataSrc: "",
            cache: false,
        },

        columns: [
            { data: "name" },
            { className: "text-end", data: "quantity" },
            {
                className: "text-end",
                data: "id",
            },
            // hidden columns,
            { data: "type" },
            { data: "type_display" },
        ],

        lengthMenu: [
            [10, 25, 50, 100, -1],
            [10, 25, 50, 100, blueprintsSettings.translation.all],
        ],

        paging: dataTablesPaging,

        pageLength: dataTablesPageLength,

        columnDefs: [
            { sortable: false, targets: [2] },
            { visible: false, targets: [3, 4] },
            {
                // The `data` parameter refers to the data for the cell (defined by the
                // `data` option, which defaults to the column being worked with, in
                // this case `data: 0`.
                render: function (data, type, row) {
                    if (type === "display") {
                        // the server has already escaped the name
                        return '<button type="button" class="btn btn-danger btn-sm btn-square" ' +
                            'data-bs-toggle="modal" data-bs-target="#modalRemoveOwner" ' +
                            'data-url="' + removeOwnerUrl(data) + '" data-name="' + row.name + '" ' +
                            'aria-label="' + removeBlueprintsText + '" title="' + removeBlueprintsText + '">' +
                            '<span class="fas fa-trash"></span></button>';
                    }

                    return data;
                },
                targets: [2],
            },
            {
                render: function (data, type, row) {
                    if (type === "display") {
                        var type_display = row.type_display;

                        if (row.type === "corporate") {
                            return '<span class="fas fa-briefcase" aria-label="' + type_display + '" title="' + type_display + '"></span> ' + data;
                        } else if (row.type === "personal") {
                            return '<span class="fas fa-user" aria-label="' + type_display + '" title="' + type_display + '"></span> ' + data;
                        } else {
                            return "";
                        }
                    }

                    return data;
                },
                targets: [0],
            }
        ],

        order: [
            [0, "asc"],
        ],
    });
});
