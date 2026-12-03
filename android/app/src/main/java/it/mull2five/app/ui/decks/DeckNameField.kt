package it.mull2five.app.ui.decks

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import it.mull2five.app.R

/**
 * Il nome del mazzo: si sceglie fra quelli del formato (`GET /decks/names`) con la
 * freccia, o si scrive se non c'è. Mentre si scrive l'elenco si accorcia.
 */
@Composable
fun DeckNameField(value: String, names: List<String>, onChange: (String) -> Unit, modifier: Modifier = Modifier) {
    var open by remember { mutableStateOf(false) }
    // Aprendo con la freccia si vedono tutti; scrivendo, solo quelli che somigliano.
    var filter by remember { mutableStateOf(false) }
    val shown = if (filter && value.isNotBlank()) names.filter { it.contains(value.trim(), ignoreCase = true) } else names
    Column(modifier) {
        OutlinedTextField(
            value,
            {
                onChange(it.take(120))
                filter = true
                open = it.isNotBlank()
            },
            label = { Text(stringResource(R.string.deck_played_name)) },
            trailingIcon = {
                if (names.isNotEmpty()) {
                    IconButton(onClick = {
                        filter = false
                        open = !open
                    }) { Icon(Icons.Filled.ArrowDropDown, stringResource(R.string.deck_played_name_pick)) }
                }
            },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        if (open && shown.isNotEmpty()) {
            Surface(tonalElevation = 3.dp, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.heightIn(max = 240.dp).verticalScroll(rememberScrollState())) {
                    shown.forEach { name ->
                        DropdownMenuItem(
                            text = { Text(name) },
                            onClick = {
                                onChange(name)
                                open = false
                            },
                        )
                    }
                }
            }
        }
    }
}
