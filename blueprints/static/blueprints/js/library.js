/* global blueprintsSettings */

$(document).ready(function () {
    "use strict";

    var listDataUrl = blueprintsSettings.listDataUrl;
    var listDataFddUrl = blueprintsSettings.listDataFddUrl;
    var viewBlueprintModalUrl = blueprintsSettings.viewBlueprintModalUrl;
    var dataTablesPageLength = blueprintsSettings.dataTablesPageLength;
    var dataTablesPaging = blueprintsSettings.dataTablesPaging;
    var viewBlueprintText = blueprintsSettings.translation.viewBlueprint;
    var requestBlueprintText = blueprintsSettings.translation.requestBlueprint;
    var yesText = blueprintsSettings.translation.yes;
    var inUseText = blueprintsSettings.translation.inUse;
    var canViewLocations = blueprintsSettings.canViewLocations;

    var filterDropDown = {
        columns: [
            {
                idx: 3,
                title: blueprintsSettings.translation.filterOwner,
            },
            { idx: 4 },
            { idx: 5 },
            {
                idx: 6,
                title: blueprintsSettings.translation.filterIsOriginal,
            },
        ],
        ajax: listDataFddUrl,
        autoSize: false,
        bootstrap: true,
        bootstrap_version: 5,
        labelFilter: blueprintsSettings.translation.filterBy,
    }

    if (blueprintsSettings.canViewIndustryJobs) {
        filterDropDown.columns.push({
            idx: 10,
            title: blueprintsSettings.translation.filterInUse,
        })
    }

    if (blueprintsSettings.canAddBlueprints) {
        filterDropDown.columns.push({
            idx: 11,
            title: blueprintsSettings.translation.filterCanBeRequested,
        })
    }

    if (canViewLocations) {
        filterDropDown.columns.unshift({
            idx: 9,
            title: blueprintsSettings.translation.filterLocation,
        })
    }

    filterDropDown.columns.forEach(function (column) {
        column.labelDropdownAll = blueprintsSettings.translation.all;
    });

    function modalButton(url, text, icon) {
        return (
            '<button type="button" class="btn btn-sm btn-secondary btn-square" ' +
            'data-bs-toggle="modal" ' +
            'data-bs-target="#modalViewBlueprintContainer" ' +
            'data-ajax_url="' + url + '" ' +
            'aria-label="' + text + '" ' +
            'title="' + text + '">' +
            '<span class="fas ' + icon + '"></span>' +
            '</button>'
        );
    }

    /* dataTable def */
    $("#table-blueprints").DataTable({
        ajax: {
            url: listDataUrl,
            cache: false,
        },

        "processing": true,
        "serverSide": true,
        columns: [
            {
                name: "eve_type_icon",
                target: [0],
                data: "eve_type_icon"
            },
            {
                name: "eve_type",
                target: [1],
                data: "eve_type"
            },
            {
                className: "text-end",
                name: "quantity",
                target: [2],
                data: 'quantity'
            },
            {
                name: "owner",
                target: [3],
                data: 'owner',
                render: {
                    _: 'display',
                    sort: 'sort'
                }
            },
            {
                className: "text-end",
                name: "material_efficiency",
                target: [4],
                data: 'material_efficiency'
            },
            {
                className: "text-end",
                name: "time_efficiency",
                target: [5],
                data: 'time_efficiency'
            },
            {
                className: "text-center",
                name: "is_original",
                target: [6],
                data: 'is_original',
                render: function (data, type) {
                    if (type !== "display") {
                        return data;
                    }
                    if (data !== "Yes") {
                        return "";
                    }
                    return (
                        '<span class="fas fa-check" aria-hidden="true"></span>' +
                        '<span class="visually-hidden">' + yesText + '</span>'
                    );
                }
            },
            {
                className: "text-end",
                name: "runs",
                target: [7],
                data: 'runs'
            },
            { className: "text-end text-nowrap", name: "pk", target: [8], data: 'pk' },
            // hidden columns
            { name: "location", target: [9], data: 'location' },
            { name: "is_in_use", target: [10], data: 'is_in_use' },
            { name: "can_be_requested", target: [11], data: 'can_be_requested' },
        ],

        lengthMenu: [
            [10, 25, 50, 100, -1],
            [10, 25, 50, 100, blueprintsSettings.translation.all],
        ],

        paging: dataTablesPaging,

        pageLength: dataTablesPageLength,

        columnDefs: [
            { sortable: false, targets: [0, 2, 8, 11] },
            { visible: false, targets: [9, 10, 11] },
            { searchable: false, targets: [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] },
            {
                render: function (data, type, row) {
                    if (type === "display") {
                        var url = viewBlueprintModalUrl + "?blueprint_id=" + data;
                        var buttons = modalButton(url, viewBlueprintText, "fa-info");
                        if (row.can_be_requested === "yes") {
                            buttons =
                                modalButton(url + "&action=request", requestBlueprintText, "fa-copy") +
                                " " +
                                buttons;
                        }
                        return buttons;
                    }

                    return data;
                },
                targets: [8],
            },

        ],

        order: [
            [canViewLocations ? 9 : 1, "asc"],
        ],

        filterDropDown: filterDropDown,

        drawCallback: function (settings) {
            var api = this.api();
            var rows = api.rows({ page: "current" }).nodes();
            var last = null;
            if(canViewLocations) {
                api.column(9, { page: "current" })
                    .data()
                    .each(function (group, i) {
                        if (last !== group) {
                            $(rows)
                                .eq(i)
                                .before(
                                    '<tr class="tr-group fw-bold bg-secondary"><td colspan="9">' +
                                    group +
                                    "</td></tr>"
                                );

                            last = group;
                        }
                    });
            }
        },
        createdRow: function (row, data) {
            if (data.is_in_use) {
                $("td:eq(1)", row).append(
                    " ",
                    $("<span>").addClass("badge text-bg-info").text(inUseText)
                );
            }
        },
    });
});
