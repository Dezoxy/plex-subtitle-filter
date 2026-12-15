workspace "Plex subtitle filter" "Architecture of the Plex scanner patch and its inventory check." {
    !identifiers hierarchical
    !impliedRelationships false

    configuration {
        scope softwaresystem
    }

    model {
        filter = softwareSystem "Plex subtitle filter" "Hides eligible embedded subtitle tracks from the Plex catalogue during analysis." {
            !docs overview
            !adrs decisions
        }

        !include model/people-systems.dsl
        !include model/containers.dsl
    }

    views {
        !include model/views.dsl

        styles {
            !include model/styles-shared.dsl
        }
    }
}
